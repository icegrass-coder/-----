"""第六课：在终端观察 Deep Agent 调用 Python 工具。"""
import argparse
import re
from math import ceil

from deepagents import create_deep_agent
from langchain.agents.middleware import wrap_model_call
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.tools import tool

from course_model import LABEL, MODEL, PROVIDER, course_model

EXAMPLE = "帮我拟一条待办，学习 Redis 消息队列，预计 65 分钟。"


@tool
def draft_todo(title: str, minutes: int) -> str:
    """生成待办草稿。title 是任务标题，minutes 是预计总分钟数。"""
    title = title.strip()
    if not title or minutes <= 0:
        return "参数无效，请提供标题和正整数分钟数。"
    blocks = ceil(minutes / 25)
    return f"【草稿】{title}｜预计 {minutes} 分钟｜按每段最多 25 分钟，分 {blocks} 段"


def build_agent(todo_tool=draft_todo, *, checkpointer=None):
    """第六课默认只生成草稿，第七课传入需要本人确认的工具。"""
    @wrap_model_call
    def focus_on_draft(request, handler):
        return handler(request.override(tools=[todo_tool]))

    model = course_model()
    if PROVIDER == "ollama":
        # 框架还会添加系统指令，单独给本课留出更多上下文。
        model = model.model_copy(update={"num_ctx": 8192})
    return create_deep_agent(
        model=model,
        tools=[todo_tool],
        checkpointer=checkpointer,
        middleware=[focus_on_draft],
        system_prompt=(
            f"你是田周的中文待办草稿助手。任务和时长齐全时，调用一次 {todo_tool.name}，"
            "把小时换算成分钟。缺信息先追问，不要猜。拿到结果后用中文简短回复，"
            "保留工具给出的分段数。只生成草稿，不得声称已在钉钉创建。"
        ),
    )


def run_agent(agent, question):
    # 小模型有时会自行填入 30 分钟。本课要求显式给出数字时长。
    if not re.search(r"\d\s*(?:分钟|小时)", question):
        return "请补充预计时长，用数字写出，例如「整理会议纪要，预计 30 分钟」，再提交完整任务。"
    # 每次收到一份新的图状态，只打印新增的消息。
    previous = 0
    messages = []
    state = {"messages": [("user", question)]}
    for snapshot in agent.stream(state, config={"recursion_limit": 20}, stream_mode="values"):
        messages = snapshot["messages"]
        for msg in messages[previous:]:
            if isinstance(msg, AIMessage):
                for call in msg.tool_calls:
                    print("模型请求工具", call["name"], call["args"], flush=True)
            elif isinstance(msg, ToolMessage):
                print("工具返回", msg.name, msg.text, flush=True)
        previous = len(messages)
    final = messages[-1] if messages else None
    if not isinstance(final, AIMessage) or final.tool_calls or not final.text.strip():
        raise RuntimeError("未收到最终回答")
    return final.text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("question", nargs="?", default=EXAMPLE, help="用引号包住任务和预计时长")
    question = parser.parse_args().question
    print(f"第六课 | {LABEL} / {MODEL} | 仅演示，不写入钉钉")
    print("你的请求", question, flush=True)
    try:
        print("最终回答", run_agent(build_agent(), question))
    except Exception as error:
        raise SystemExit(f"运行失败（{type(error).__name__}），请先运行 check_model.py 检查模型。") from None
