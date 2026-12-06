"""LangGraph 主从（Supervisor-Worker）架构 + 动态重写（rewrite）示例。

图结构：
    START → supervisor
    supervisor ──有下一步指令──→ worker ──→ rewrite ──→ supervisor
    supervisor ──信息够了──────→ END
    worker 内部：普通工具调用 → tools 子步骤；ask_human → human 子步骤

和上一版（work1 原版）的区别：
1. 原来 chatbot 一个节点既决策又执行，现在拆成两个角色：
   - supervisor（主）：只做决策，读 state["plan"]，决定下一步让从节点做什么，
     并把指令写进 state["next_task"]，自己不再调用模型生成最终回答以外的工具。
   - worker（从）：只执行主节点给的指令，本轮结束把执行结果写回 state["observations"]。
2. 新增 rewrite 节点：每轮 worker 执行完，rewrite 读取最新工具/人工结果，
   重写 state["draft"]（当前答案草稿）与 state["next_task_hint"]（对主节点的建议），
   主节点下一轮会看到这份草稿与建议，从而实现"主从结果随时根据中间工具结果动态调整"。
3. supervisor 的决策函数 decide() 里显式读 draft + observations + hint，
   所以任何一次工具结果变化都会改变主节点的下一步选择。

保留原版能力：ask_human 工具 + human 节点（真正的 input() 在 human_node）、
messages 用 add_messages 追加、InMemorySaver + thread_id 多轮记忆、graph6.png 导出。
"""

from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class State(TypedDict):
    """整张图共享的状态。

    messages      : 完整对话历史，add_messages 追加，不要手动覆盖。
    observations  : worker 每轮执行结果（工具/人工）的累积记录，供主节点调整策略。
    draft         : rewrite 节点维护的当前答案草稿，主节点每轮都会读到它。
    next_task     : supervisor 写入的"本轮指令"，worker 照着执行。
    next_task_hint: rewrite 给主节点的建议，例如"还缺参数，先问用户"。
    plan          : 主节点的整体计划，可被 rewrite 结果动态改写。
    steps         : 已执行轮数，用于兜底防止无限循环。
    """

    messages: Annotated[list, add_messages]
    observations: list[str]
    draft: str
    next_task: str
    next_task_hint: str
    plan: str
    steps: int


# ---------------- 工具 ----------------

OUT_OF_SCOPE = "OUT_OF_SCOPE"


class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称")


class AddInput(BaseModel):
    a: int = Field(description="第一个数")
    b: int = Field(description="第二个数")


class AskHumanInput(BaseModel):
    question: str = Field(description="需要用户确认、选择或补充的问题")


@tool(args_schema=GetWeatherInput)
def get_weather(city: str) -> str:
    """获取城市天气（演示工具，返回固定结果，不访问真实接口）"""
    return f"{city} 的天气是晴天。"


@tool(args_schema=AddInput)
def add(a: int, b: int) -> int:
    """计算两个整数之和"""
    return a + b


@tool(args_schema=AskHumanInput)
def ask_human(question: str) -> str:
    """需要用户确认或补充信息时，向人类提问。"""
    # 函数体为空：它只是"请求人工"的标记，真正的 input() 在 human_node。
    return ""


TOOLS = [get_weather, add, ask_human]
TOOL_MAP = {item.name: item for item in TOOLS}

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)
model_with_tools = model.bind_tools(TOOLS)

SUPERVISOR_PROMPT = SystemMessage(content=(
    "你是主控节点 supervisor，只负责决策，不直接回答用户。"
    "你会看到：当前答案草稿 draft、已获得的观察 observations、rewrite 的建议 hint、整体计划 plan。"
    "请判断下一步应该让执行节点 worker 做什么："
    "需要天气就要求调用 get_weather；需要算术就要求调用 add；"
    "缺信息或用户要求转人工就要求调用 ask_human；"
    "如果 draft 已经能完整回答用户，就输出 FINISH。"
    "不要编造工具结果，也不要自己给出最终答案。"
))

WORKER_PROMPT = SystemMessage(content=(
    "你是执行节点 worker，只能执行主控给出的任务。"
    "如果任务需要工具，必须调用对应工具，不要自己编造结果。"
    "当用户消息里出现“转人工”时，必须调用 ask_human，"
    "question 填“用户请求转人工，请说明需要什么帮助”。"
    "拿到工具或人工的回复后不要下结论，把结果留给 rewrite 节点汇总。"
))

REWRITE_PROMPT = SystemMessage(content=(
    "你是重写节点 rewrite，负责把中间结果整理成面向用户的回答。"
    "只输出回答本身，不要解释你的过程；信息不足时只输出缺什么。"
))

MAX_STEPS = 5  # steps 兜底，避免 4b 模型忘记输出 FINISH 时无限循环


# ---------------- 节点 ----------------

def _transcript(state: State) -> str:
    """把对话历史压成文本，供主节点/重写节点读取最新上下文。"""
    lines = []
    for msg in state.get("messages", []):
        role = msg.__class__.__name__
        content = (msg.content or "").strip()
        if content:
            lines.append(f"{role}: {content}")
    return "\n".join(lines[-8:])


def supervisor(state: State) -> dict:
    """主节点：只做决策。

    它读 draft / observations / hint，产出 next_task 交给 worker；
    如果判断草稿已够完整，就把 next_task 写成 FINISH，条件边随后结束整张图。
    新的一轮用户输入到来时，重置轮数与草稿，避免上一轮内容干扰。
    """
    last = state["messages"][-1]
    new_turn = isinstance(last, HumanMessage)
    steps = 0 if new_turn else state.get("steps", 0)
    draft = "" if new_turn else state.get("draft", "")

    if steps >= MAX_STEPS:
        return {"next_task": "FINISH", "steps": steps, "draft": draft}

    context = (
        f"用户对话：\n{_transcript(state)}\n\n"
        f"当前草稿 draft：{draft or '（空）'}\n"
        f"已获得观察 observations：{' | '.join(state.get('observations', [])) or '（空）'}\n"
        f"rewrite 建议 hint：{state.get('next_task_hint') or '（空）'}\n"
        f"已执行轮数：{steps}\n"
        "请只输出下一步任务，或输出 FINISH。"
    )
    reply = model.invoke([SUPERVISOR_PROMPT, HumanMessage(content=context)])
    task = (reply.content or "").strip()

    # 4b 模型偶尔会输出空内容或长篇解释，这里做一次保守归一化
    if not task:
        task = "FINISH"
    if "FINISH" in task.upper():
        task = "FINISH"
    return {"next_task": task, "steps": steps, "draft": draft}


def worker(state: State) -> dict:
    """从节点：只执行主节点给的 next_task。

    需要工具时返回带 tool_calls 的 AIMessage，由条件边转去 tools / human；
    不需要工具时直接把执行结果记进 observations，交给 rewrite 更新草稿。
    """
    task = state.get("next_task", "")
    context = (
        f"主控任务：{task}\n"
        f"当前草稿：{state.get('draft') or '（空）'}\n"
        f"已知观察：{' | '.join(state.get('observations', [])) or '（空）'}"
    )
    reply = model_with_tools.invoke(
        [WORKER_PROMPT, HumanMessage(content=context)] + state["messages"]
    )
    if getattr(reply, "tool_calls", None):
        return {"messages": [reply]}

    observation = f"[worker] {reply.content or '（无输出）'}"
    return {
        "messages": [reply],
        "observations": state.get("observations", []) + [observation],
    }


def route_supervisor(state: State) -> str:
    """主节点的条件边：FINISH 就结束，否则交给从节点执行。"""
    return END if state.get("next_task") == "FINISH" else "worker"


def route_worker(state: State) -> str:
    """从节点执行后：有工具调用就分派，否则直接去 rewrite 汇总。"""
    last = state["messages"][-1]
    tool_calls = getattr(last, "tool_calls", None)
    if not tool_calls:
        return "rewrite"
    if any(call["name"] == "ask_human" for call in tool_calls):
        return "human"
    return "tools"


def tool_node(state: State) -> dict:
    """执行 worker 请求的普通工具，并把结果同时写进 observations。"""
    last = state["messages"][-1]
    outputs, notes = [], []
    for call in last.tool_calls:
        result = TOOL_MAP[call["name"]].invoke(call["args"])
        print(f"[tools] {call['name']}({call['args']}) -> {result}")
        outputs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
        notes.append(f"[tools] {call['name']} -> {result}")
    return {"messages": outputs, "observations": state.get("observations", []) + notes}


def human_node(state: State) -> dict:
    """人工节点：ask_human 在这里真正 input()；其他工具调用一并执行补齐 tool_call_id。"""
    last = state["messages"][-1]
    outputs, notes = [], []
    for call in last.tool_calls:
        if call["name"] == "ask_human":
            question = call["args"].get("question", "请补充信息")
            print(f"\n[human] 模型需要你的帮助: {question}")
            answer = input("你的回复: ").strip() or "（用户未输入）"
            outputs.append(ToolMessage(content=answer, tool_call_id=call["id"]))
            notes.append(f"[human] 问：{question} 答：{answer}")
        else:
            result = TOOL_MAP[call["name"]].invoke(call["args"])
            print(f"[tools] {call['name']}({call['args']}) -> {result}")
            outputs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
            notes.append(f"[tools] {call['name']} -> {result}")
    return {
        "messages": outputs,
        "observations": state.get("observations", []) + notes,
    }


def rewrite(state: State) -> dict:
    """重写节点：用最新一条观察覆写草稿，并给主节点下一步建议。

    这就是"主从结果根据中间工具结果动态调整"的落点：
    每次工具/人工返回后，draft 与 hint 都会更新，主节点下一轮据此重新决策。
    """
    observations = state.get("observations", [])
    latest = observations[-1] if observations else "（本轮没有新的工具结果）"
    user_msgs = [m.content for m in state.get("messages", []) if isinstance(m, HumanMessage)]
    context = (
        f"用户最近的问题：{user_msgs[-1] if user_msgs else '（空）'}\n"
        f"当前草稿：{state.get('draft') or '（空）'}\n"
        f"最新观察：{latest}\n"
        "请用中文重写一份面向用户的回答；若仍缺信息，只说明缺什么。"
    )
    reply = model.invoke([REWRITE_PROMPT, HumanMessage(content=context)])
    draft = (reply.content or "").strip()
    if not draft:
        # 小模型偶尔返回空内容：人工结果用固定话术兜底，工具结果直接展示
        draft = (
            "好的，已收到你的回复，请告诉我你具体需要什么帮助。"
            if latest.startswith("[human]")
            else latest
        )

    if "用户未输入" in latest:
        hint = "人工没有给出有效信息，请让 worker 再次调用 ask_human 追问"
    elif "缺" in draft or "无法" in draft:
        hint = "草稿显示信息不足，请让 worker 继续调用工具或向用户追问"
    else:
        hint = "已有新结果，请判断草稿能否直接回答；可以就输出 FINISH"

    return {
        "draft": draft,
        "next_task_hint": hint,
        "steps": state.get("steps", 0) + 1,
    }


# ---------------- 建图 ----------------

graph = StateGraph(State)

graph.add_node("supervisor", supervisor)  # 主
graph.add_node("worker", worker)          # 从
graph.add_node("tools", tool_node)        # 从节点的工具子步骤
graph.add_node("human", human_node)       # 从节点的人工子步骤
graph.add_node("rewrite", rewrite)        # 动态覆写结果

graph.add_edge(START, "supervisor")
graph.add_conditional_edges("supervisor", route_supervisor, ["worker", END])
graph.add_conditional_edges("worker", route_worker, ["tools", "human", "rewrite"])
graph.add_edge("tools", "rewrite")
graph.add_edge("human", "rewrite")
graph.add_edge("rewrite", "supervisor")

checkpoint = InMemorySaver()
compiled_graph = graph.compile(checkpointer=checkpoint)

out = Path(__file__).resolve().parent / "graph7.png"
compiled_graph.get_graph().draw_mermaid_png(output_file_path=str(out))


# ---------------- 交互 ----------------

config = {"configurable": {"thread_id": "test7"}}

print("输入 exit / quit 退出。试试：1+2 等于几、转人工、北京天气")
while True:
    try:
        user_input = input("\n你: ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if user_input.lower() in {"exit", "quit", "q"}:
        break
    if not user_input:
        continue

    result = compiled_graph.invoke(
        {"messages": [HumanMessage(content=user_input)]},
        config,
    )
    print(f"bot: {result.get('draft') or result['messages'][-1].content}")
