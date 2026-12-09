from langchain_ollama import ChatOllama

from langgraph.graph.message import MessagesState

from langgraph.checkpoint.memory import InMemorySaver

from langchain_core.tools import tool
from pydantic import BaseModel,Field

from langgraph.prebuilt import ToolNode

from langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder

from langgraph.graph import StateGraph,START,END


from langchain_core.messages import ToolMessage


model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)


class Weather(BaseModel):
    city: str = Field(description="The city to get the weather of")


@tool(args_schema=Weather)
def get_weather(city: str) -> str:
    """获取指定城市的天气信息"""
    return f"{city}的天气是晴天"

class AddTwoNumbers(BaseModel):
    a: int = Field(description="The first number to add")
    b: int = Field(description="The second number to add")

@tool(args_schema=AddTwoNumbers)
def add_two_numbers(a: int, b: int) -> int:
    """将两个数字相加"""
    return a + b


tool_list = [get_weather,add_two_numbers]

model_with_tools = model.bind_tools(tool_list)


tool_node = ToolNode(tools=tool_list)


PROMPT = ChatPromptTemplate.from_messages([
        ("system", "你是一个助手，回答用户的问题"),
        MessagesPlaceholder(variable_name="messages"),
])

CHATBOT_CHAIN = PROMPT | model_with_tools


def chatbot(state: MessagesState):

    res = CHATBOT_CHAIN.invoke(state["messages"])

    return {"messages": [res]}



def continue_to_tool(state: MessagesState):
    if state["messages"][-1].tool_calls:
        return "tool_node"
    else:
        return END


builder = StateGraph(MessagesState)

builder.add_node("chatbot", chatbot)
builder.add_node("tool_node", tool_node)

builder.add_edge(START, "chatbot")
builder.add_conditional_edges("chatbot", continue_to_tool,["tool_node", END])
builder.add_edge("tool_node", "chatbot")


checkpointer = InMemorySaver()


graph = builder.compile(checkpointer=checkpointer,interrupt_before=["tool_node"])

res = graph.stream({"messages": [{"role": "user", "content": "63527514+5242728722等于多少"}]},
                   config={"configurable": {"thread_id": "user_1"}},
                   stream_mode="updates")


for chunk in res:
    for node,values in chunk.items():
        print(f"node:{node}")
        print(values)
        print("--------------------------------")


state_snapshot = graph.get_state(config={"configurable": {"thread_id": "user_1"}})

print(state_snapshot.values)


print("工具校验")

state_config = {"configurable": {"thread_id": "user_1"}}
tool_calls = state_snapshot.values["messages"][-1].tool_calls

if not tool_calls:
    print("模型未调用工具，流程已结束")

else:
    ALLOWED_TOOLS = {"get_weather"}
    denied_calls = [call for call in tool_calls if call["name"] not in ALLOWED_TOOLS]

    if not denied_calls:
        for chunk in graph.stream(None, config=state_config, stream_mode="values"):
            print(chunk)
            print("--------------------------------")

    else:
        print("工具权限不足，拒绝执行：" + ", ".join(call["name"] for call in denied_calls))

        # 每个 tool_call 都要回一条 ToolMessage，否则消息协议不完整
        denial_messages = [
            ToolMessage(
                content="你没有使用该工具的权限，无法获取结果,请直接回复用户",
                tool_call_id=call["id"],
            )
            for call in tool_calls
        ]

        graph.update_state(state_config, {"messages": denial_messages}, as_node="tool_node")

        for chunk in graph.stream(None, config=state_config, stream_mode="values"):
            print(chunk)
            print("--------------------------------")














    