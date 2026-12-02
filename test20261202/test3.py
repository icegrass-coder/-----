from langchain_ollama import ChatOllama

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from pydantic import BaseModel, Field

from langchain.messages import ToolMessage
from langchain.tools import tool
import os

from bash_tool import evaluate_from_args, execute_from_args, run_bash_command, set_allowed_root

model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")

set_allowed_root(os.getcwd())


class GetWeatherInput(BaseModel):
    city: str = Field(description="城市名称")


class AddInput(BaseModel):
    a: int = Field(description="第一个数")
    b: int = Field(description="第二个数")


@tool(args_schema=GetWeatherInput)
def get_weather(city) -> str:
    """获取城市天气"""
    return f"The weather in {city} is sunny."


@tool(args_schema=AddInput)
def add(a, b) -> int:
    """相加"""
    return a + b


def run_tool(tool_name: str, parameters: dict) -> str:
    if tool_name == "get_weather":
        result = get_weather.invoke(parameters)
        return f"The weather in {parameters['city']} is {result}"
    if tool_name == "add":
        result = add.invoke(parameters)
        return f"The result of adding {parameters['a']} and {parameters['b']} is {result}"
    if tool_name == "run_bash_command":
        evaluation = evaluate_from_args(parameters)
        if evaluation.action == "ask":
            print("需要确认后才会执行")
            print(f"命令: {evaluation.command}")
            print(f"原因: {evaluation.reason}")
            answer = input("允许执行? [y/N] ").strip().lower()
            if answer == "y":
                result = execute_from_args(parameters, user_approved=True)
            else:
                result = "Error: 用户拒绝执行该命令。"
        else:
            result = execute_from_args(parameters, user_approved=False)
        return f"The result of running the command {parameters.get('command', '')} is {result}"
    return "工具不存在"


model_with_tools = model.bind_tools([get_weather, add, run_bash_command])

history = []

chat_prompt = ChatPromptTemplate.from_messages([
    (
        "system",
        "你是一个 coding agent，当前工作目录是 {dir}。"
        "需要查看或修改文件时，调用 run_bash_command。"
        "这个工具在 Windows 上执行 PowerShell 命令，请用 PowerShell 写法，"
        "例如 Get-ChildItem、Get-Content、Get-Location，不要用 ls -la 这类 POSIX 参数。"
        "只读命令会直接执行。写入、删除和网络命令必须等用户确认后才会执行。"
        "Stop-Computer、Restart-Computer、删除根目录、命令替换会被直接拒绝。",
    ),
    MessagesPlaceholder(variable_name="history"),
])


chain = chat_prompt | model_with_tools

MAX_TOOL_ROUNDS = 3   # 同一个问题最多允许模型发起 3 轮工具调用

while True:
    if len(history) == 0 or not isinstance(history[-1], ToolMessage):
        user_input = input("请输入你的问题: ")
        history.append({"role": "user", "content": user_input})
        tool_rounds = 0   # 新问题，计数清零

    # 超过上限就不再调用工具，直接放弃这一轮，等待用户重新提问
    if tool_rounds >= MAX_TOOL_ROUNDS:
        print(f"已达到单次提问的工具调用上限（{MAX_TOOL_ROUNDS} 轮），已停止调用，请重新提问。")
        history.append({"role": "assistant", "content": f"（本轮工具调用已达上限 {MAX_TOOL_ROUNDS} 轮）"})
        tool_rounds = 0
        continue

    res = chain.invoke({"history": history, "dir": os.getcwd()})

    if res.tool_calls:
        tool_rounds += 1          # 模型每发起一次调用就记一轮
        history.append(res)       # 先记录模型的调用意图，否则下一轮模型看不到自己调过什么
        for call in res.tool_calls:
            tool_name = call["name"]
            parameters = call["args"]
            print(call)
            result = run_tool(tool_name, parameters)
            print(f"[{tool_name}] {result}")
            history.append(ToolMessage(content=result, tool_call_id=call["id"]))
    else:
        print(res.content)
        history.append({"role": "assistant", "content": res.content})
        tool_rounds = 0
