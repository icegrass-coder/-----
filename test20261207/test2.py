from langchain.agents import create_agent
from langchain_ollama import ChatOllama

from pydantic import BaseModel, Field

from langchain.messages import SystemMessage

from dataclasses import dataclass

from langgraph.checkpoint.memory import InMemorySaver

from langchain.agents.structured_output import ProviderStrategy

from langchain.agents.middleware.types import AgentState

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)


class State(AgentState):
    # AgentState 是 TypedDict，不支持默认值；需要默认值就在 invoke 的输入里传
    city: str


@dataclass
class Context:
    user_id: str


# 输出的参数
class Arguments(BaseModel):
    money: float = Field(description="从用户的问题中提取支付的金额，单位：元")
    state: str = Field(description="从用户的问题中提取支付的状态")
    pay: str = Field(description="从用户的问题中提取支付的方式")


agent = create_agent(

    model=model,
    system_prompt=SystemMessage(content="你是一个中文助手，负责从用户描述中提取支付信息。所有字段值都用中文填写。"),
    state_schema=State,
    context_schema=Context,
    checkpointer=InMemorySaver(),
    # response_format=ToolStrategy(Arguments),  # tool_calls
    response_format=ProviderStrategy(Arguments),  # json_schema
)


res = agent.invoke({"messages": [{"role": "user", "content": "我买蛋白粉花了100元，显示是支付成功了，我的支付宝有截图"}], },
                   context=Context(user_id="123"),
                   config={"configurable": {"thread_id": "123"}},
                   )

print(res["structured_response"].model_dump_json())
