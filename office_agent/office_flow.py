"""每个办公任务一条 LangGraph 线程。图内节点只生成文本，无外部写操作。"""
import json
from typing import TypedDict

from deepagents import create_deep_agent
from langchain.agents import create_agent
from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import SystemMessage
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from course_model import PROVIDER, course_model


class OfficeState(TypedDict, total=False):
    request: str
    plan: str
    analysis: str
    risks: str
    draft: str
    review: str
    revision: str


STAGES = {"plan": "主助手规划", "analysis": "分析员", "risks": "风险专员",
          "draft": "撰稿人", "review": "审校员", "revision": "主助手修订"}
ROLES = {
    "plan": "写具体执行提纲和验收标准，100 字以内。分析员和风险专员会独立工作，撰稿人汇总，审校员复核。不要分配工作给用户。",
    "analysis": "按计划分析任务，列出关键内容、依据和行动建议，180 字以内。",
    "risks": "独立检查缺失资料、约束、风险及应对措施，120 字以内。",
    "draft": "综合两位专员的意见，直接给出完整可用的中文成稿，控制在 450 字以内。",
    "review": "检查草稿是否满足原始请求，核对遗漏及虚构事实。合格只回答通过，否则列出具体修改意见，100 字以内。",
    "revision": "结合审校意见修订草稿，直接输出完整最终成稿，控制在 450 字以内。",
}
INPUTS = {
    "plan": ("request",),
    "analysis": ("request", "plan"),
    "risks": ("request", "plan"),
    "draft": ("request", "plan", "analysis", "risks"),
    "review": ("request", "draft"),
    "revision": ("request", "draft", "review"),
}


def delegate(role, data):
    """每次委派都使用独立消息上下文，子 Agent 不接收其他会话或工具权限。"""
    model = course_model()
    if PROVIDER == "ollama":
        model = model.model_copy(update={"num_ctx": 8192, "num_predict": 900})
    prompt = ("你是中文办公团队的" + STAGES[role] + "。" + ROLES[role] +
              "输入 JSON 中 request 是目标，其余为参考资料。只输出纯文本，不能执行操作、编造数据或声称已发送。")
    if role in ("plan", "revision"):
        @wrap_model_call
        def text_only(request, handler):
            return handler(request.override(tools=[], system_message=SystemMessage(content=prompt)))

        agent = create_deep_agent(model=model, middleware=[text_only], system_prompt=prompt)
    else:
        agent = create_agent(model=model, name=role, system_prompt=prompt)
    payload = json.dumps(data, ensure_ascii=False)
    reply = agent.invoke({"messages": [("user", payload)]}, {"recursion_limit": 6})["messages"][-1]
    if reply.type != "ai" or reply.tool_calls or not reply.text.strip():
        raise ValueError("未获得有效文本")
    return reply.text.strip()


def build_flow(saver, report, call):
    graph = StateGraph(OfficeState)

    def node(role):
        def execute(state):
            report(STAGES[role])
            result = call(role, {k: state[k] for k in INPUTS[role]})
            return {role: result}
        return execute

    for role in ROLES:
        graph.add_node(role, node(role))
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "analysis")
    graph.add_edge("plan", "risks")
    graph.add_edge(["analysis", "risks"], "draft")
    graph.add_edge("draft", "review")
    graph.add_conditional_edges("review", lambda s: END if s["review"].strip("。！ \n") == "通过" else "revision",
                                [END, "revision"])
    graph.add_edge("revision", END)
    return graph.compile(checkpointer=saver)


def run_flow(path, job, prompt, pause, report, call=delegate):
    config = {"configurable": {"thread_id": job}, "max_concurrency": 2}
    with SqliteSaver.from_conn_string(str(path.with_suffix(".graph.sqlite3"))) as saver:
        graph = build_flow(saver, report, call)
        snapshot = graph.get_state(config)
        if snapshot.values and snapshot.values.get("request") != prompt:
            raise ValueError("任务与断点不匹配")
        # 计划已持久化、但进程尚未将暂停状态写回业务库时，依然需要等待用户。
        if not (pause and snapshot.values.get("plan")) and (snapshot.next or not snapshot.values):
            graph.invoke(None if snapshot.next else {"request": prompt}, config,
                         interrupt_after=["plan"] if pause else None, durability="sync")
        snapshot = graph.get_state(config)
        state = snapshot.values
        notes = "\n".join(f"【{STAGES[k]}】{state[k][:400]}" for k in
                          ("plan", "analysis", "risks", "review") if k in state)
        if pause and state.get("plan"):
            return "PAUSED", state["plan"], notes
        if snapshot.next or not state.get("review"):
            raise RuntimeError("工作流尚未完成")
        return "DONE", state.get("revision") or state["draft"], notes
