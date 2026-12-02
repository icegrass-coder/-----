# ============================================================
# 手写版「工具调用」(function calling) 模拟
# 核心思想（三句话）：
#   1. 用 prompt 告诉模型：你有哪些工具、每个工具要什么参数
#   2. 模型不执行任何代码，只输出"我想调哪个工具 + 参数"（JSON）
#   3. 由我们自己的 Python 代码真正执行工具，再把结果交回模型做总结
# ============================================================

# ChatOllama：本地大模型客户端
from langchain_ollama import ChatOllama

# ChatPromptTemplate：构造带角色的提示词
# MessagesPlaceholder：在提示词里留插槽，运行时填入消息列表
from  langchain_core.prompts import ChatPromptTemplate,MessagesPlaceholder

# JsonOutputParser：把模型输出的 JSON 字符串解析成 Python dict
from langchain_core.output_parsers import JsonOutputParser

# 各种消息类型：本轮本文件只用到 HumanMessage / AIMessage 来手动拼历史
from langchain_core.messages import AIMessage,HumanMessage,ToolMessage,SystemMessage

# 模型对象：本地 Ollama，qwen3.5:4b
# format="json"：让 Ollama 以 JSON 语法约束输出，避免模型返回单引号等非法 JSON
model = ChatOllama(model="qwen3.5:4b",base_url="http://127.0.0.1:11434",format="json")


# ============================================================
# 模块一：工具本体（真正的 Python 函数）
# 模型只"说"要调用它，永远不会真的执行；执行发生在 L61 的 if 分支里
# ============================================================

def get_weather(city: str) -> str: # 工具函数 返回天气信息
    return f"The weather in {city} is sunny."


def add(a: int, b: int) -> int: # 工具函数 返回两个数的和
    return a + b


# ============================================================
# 模块二：提示词模板 —— 决定模型"怎么回答"
# 注意 {tool} 会被替换成 L35 的工具清单；
# {{ }} 双花括号是转义，最终在提示词里显示为单个 { }（JSON 的花括号）
# ============================================================
prompt = ChatPromptTemplate.from_messages([
    # system：规定角色 + 工具清单 + 输出格式（必须只输出一个 JSON 对象）
    ("system", '''你是一个ai助手，你有以下工具可以使用：{tool}，请根据用户的问题选择合适的工具。
你必须只输出一个 JSON 对象。
需要调用工具时：
{{"tool_name": "get_weather", "parameters": {{"city": "北京"}}}}
不需要工具时：
{{"content_message": "回复用户的内容"}}'''),
    # 插槽1：对话历史（本文件是手动往 history 列表里 append 的）
    MessagesPlaceholder(variable_name="history"),
    # 本轮用户问题
    ("human", "{input}"),
    # 插槽2：工具执行结果（放在问题之后、作为"补充信息"给模型看）
    MessagesPlaceholder(variable_name="tool_messages_test"),
])


# ============================================================
# 模块三：工具说明书（纯文本，会被填进 system 的 {tool} 占位符）
# 给模型看的"菜单"：有哪些工具、参数叫什么、类型是什么、返回什么
# 下面的例子非常重要：它相当于 few-shot，示范模型该输出什么格式
# ============================================================
tools = """
get_weather(city: str) -> str: #  city: 城市名称 工具函数 返回天气信息
add(a: int, b: int) -> int: #  a: 第一个数  b: 第二个数   工具函数 返回两个数的和

例子:{"tool_name": "get_weather", "parameters": {"city": "北京"}}

"""


# ============================================================
# 模块四：组装链 —— prompt → model → JSON 解析
# 输出 res 是一个 dict，形如 {"tool_name": "...", "parameters": {...}}
# ============================================================
chain = prompt | model | JsonOutputParser()

# 工具结果容器：存"工具执行后的返回内容"（第二轮会塞进 prompt 的插槽2）
tool_messages_test = []

# 对话历史容器：手动模拟记忆（真正的自动记忆要用 RunnableWithMessageHistory）
history = []


# ============================================================
# 第一轮：让模型"决定"调哪个工具
# 输入：问题 + 工具清单 + 空的 history / 工具结果
# 期望 res：{"tool_name": "get_weather", "parameters": {"city": "北京"}}
# ============================================================
res = chain.invoke({"input": "北京天气怎么样？", "tool": tools, "tool_messages_test": tool_messages_test, "history": history})


print(res)  # 打印模型给出的"调用意图"（还没真正执行工具）

# 手动记录本轮对话（提问 + 模型的选择），供第二轮参考
history.append(HumanMessage(content="北京天气怎么样？"))

history.append(AIMessage(content=str(res)))


# ============================================================
# 模块五：外部代码真正执行工具
# 用 **res["parameters"] 把字典展开成关键字参数传给函数
# 然后把工具结果放进 tool_messages_test，第二轮喂给模型
# 注意：这里用的是 HumanMessage 而不是 ToolMessage，属于"手写模拟"的简化做法
# ============================================================

if res["tool_name"] == "get_weather":
    print(get_weather(**res["parameters"]))  # 真正执行 Python 函数
    tool_messages_test.append(HumanMessage(content=get_weather(**res["parameters"])))
elif res["tool_name"] == "add":
    print(add(**res["parameters"]))
    tool_messages_test.append(HumanMessage(content=add(**res["parameters"])))


# ============================================================
# 第二轮：把工具结果交给模型，让它用自然语言回复用户
# 此时 prompt 里同时有：历史、本轮问题、工具返回结果
# 期望 res2：{"content_message": "北京今天天气晴朗……"}
# ============================================================
res2 = chain.invoke({"input": "请看工具消息并回复用户", "tool": tools, "tool_messages_test": tool_messages_test, "history": history})


print(res2)  # 最终给用户的回答
