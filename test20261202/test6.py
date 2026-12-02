"""LangGraph 人机协作 Agent 示例（对应上传的图片二）。

图结构：
    START → chatbot
    chatbot ──需要人工（ask_human）──→ human ──→ chatbot
    chatbot ──普通工具调用──────────→ tools ──→ chatbot
    chatbot ──没有工具调用──────────→ END

和 test5 的区别：把"数值自循环"换成了"模型-工具-人"的对话循环，
节点之间通过 messages 状态传递消息，由条件边决定下一步走向。
"""

from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class State(TypedDict):
    """整张图共享的状态：只有一份对话消息列表。

    add_messages 是 reducer：节点返回新消息时会追加到列表末尾，
    而不是像 test5 那样整段覆盖，所以多轮对话的历史能自然累积。
    """

    messages: Annotated[list, add_messages]


# ---------------- 工具 ----------------

# 下面的 Pydantic 模型只负责声明参数，@tool 会把函数名、docstring
# 和这份参数 schema 一起发给模型，模型据此决定调用哪个工具、填什么参数。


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
    # 这个函数本身不读输入，只作为"模型请求人工"的标记。
    # route 看到 ask_human 就把流程交给 human 节点，真正提问在那里发生。
    return ""


# TOOLS 交给 bind_tools，决定模型"看得见"哪些工具；
# TOOL_MAP 用于执行阶段按名字找回工具函数。
TOOLS = [get_weather, add, ask_human]
TOOL_MAP = {item.name: item for item in TOOLS}

# temperature=0 让 4b 模型的工具选择更稳定。
model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)
# bind_tools 只把工具的 schema 附加到请求里，不会执行任何工具。
model_with_tools = model.bind_tools(TOOLS)

# system 提示负责"策略"：什么时候调工具、什么时候转人工、怎么回答。
SYSTEM_PROMPT = SystemMessage(content=(
    "你是一个中文助手，可以调用工具。"
    "需要天气时调用 get_weather，需要算术时调用 add。"
    "缺少信息、需要用户确认时，必须调用 ask_human 向用户提问，不要自己编造。"
    "当用户消息里出现“转人工”时，不要自己回答，必须调用 ask_human，"
    "question 填“用户请求转人工，请说明需要什么帮助”。"
    "拿到工具或人工的回复后，用中文简洁回答。"
))


# ---------------- 节点 ----------------

def chatbot(state: State) -> dict:
    """模型节点：把 system 提示 + 全部历史发给模型，返回一条 AIMessage。

    返回的 AIMessage 可能带 tool_calls，由 route 决定下一步去 tools、
    human 还是直接结束。
    """
    response = model_with_tools.invoke([SYSTEM_PROMPT] + state["messages"])
    return {"messages": [response]}


def tool_node(state: State) -> dict:
    """工具节点：执行上一条 AIMessage 里的普通工具调用。

    一条 AIMessage 可能同时包含多个 tool_calls，这里逐个执行，
    并为每个调用生成一条带 tool_call_id 的 ToolMessage，保证消息协议完整。
    """
    last = state["messages"][-1]
    outputs = []
    for call in last.tool_calls:
        result = TOOL_MAP[call["name"]].invoke(call["args"])
        print(f"[tools] {call['name']}({call['args']}) -> {result}")
        outputs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
    return {"messages": outputs}


def human_node(state: State) -> dict:
    """人工节点：把模型的问题交给终端用户，再把回答回传给模型。

    ask_human 工具只是"请求人工"的入口，真正的 input() 在这里执行。
    回答用 ToolMessage 而不是 HumanMessage，是为了回应上一条 AIMessage
    里的 tool_calls，否则消息序列不合法。
    """
    last = state["messages"][-1]
    outputs = []
    for call in last.tool_calls:
        if call["name"] == "ask_human":
            question = call["args"].get("question", "请补充信息")
            print(f"\n[human] 模型需要你的帮助: {question}")
            answer = input("你的回复: ").strip() or "（用户未输入）"
            outputs.append(ToolMessage(content=answer, tool_call_id=call["id"]))
        else:
            # 同一条 AIMessage 里还有其他工具调用，一并执行，避免漏掉 tool_call_id
            result = TOOL_MAP[call["name"]].invoke(call["args"])
            print(f"[tools] {call['name']}({call['args']}) -> {result}")
            outputs.append(ToolMessage(content=str(result), tool_call_id=call["id"]))
    return {"messages": outputs}


def route(state: State) -> str:
    """条件边：只回答"下一步去哪"。

    没有 tool_calls → 结束；有 ask_human → 去 human；其余 → 去 tools。
    """
    last = state["messages"][-1]
    tool_calls = getattr(last, "tool_calls", None)
    if not tool_calls:
        return END
    if any(call["name"] == "ask_human" for call in tool_calls):
        return "human"
    return "tools"


# ---------------- 建图 ----------------

graph = StateGraph(State)

# 三个节点对应图片二里的三个方框
graph.add_node("chatbot", chatbot)
graph.add_node("tools", tool_node)
graph.add_node("human", human_node)

# 入口固定进 chatbot，之后由 route 决定分支
graph.add_edge(START, "chatbot")
graph.add_conditional_edges("chatbot", route, ["tools", "human", END])

# tools 和 human 处理完都回到 chatbot，形成图片里的循环
graph.add_edge("tools", "chatbot")
graph.add_edge("human", "chatbot")

# InMemorySaver 按 thread_id 保存每一步状态，让多轮对话能接上前文；
# 数据只在内存里，进程退出即丢失，生产环境可换 SqliteSaver / PostgresSaver。
checkpoint = InMemorySaver()
compiled_graph = graph.compile(checkpointer=checkpoint)

# 把这张图导出成 PNG，方便和图片二对照
out = Path(__file__).resolve().parent / "graph6.png"
compiled_graph.get_graph().draw_mermaid_png(output_file_path=str(out))


# ---------------- 交互 ----------------

# 固定 thread_id：同一个会话里连续提问，历史会从 checkpoint 恢复；
# 换成别的 thread_id 就是一段全新的对话。
config = {"configurable": {"thread_id": "test6"}}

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

    # 每次只把新的用户消息交给图，旧历史由 add_messages + checkpointer 维护
    result = compiled_graph.invoke(
        {"messages": [HumanMessage(content=user_input)]},
        config,
    )
    print(f"bot: {result['messages'][-1].content}")
