#大模型的记忆：把每轮对话（用户提问 + 模型回答）存进 MySQL，下一轮自动读回来当上下文

# RunnableWithMessageHistory：给任意链"套"上记忆外壳，负责调用前读历史、调用后写历史
from langchain_core.runnables.history import RunnableWithMessageHistory

# 内存版历史存储（本文件没用到，留作对比：数据放进程内存，程序退出就丢）
from langchain_core.chat_history import InMemoryChatMessageHistory

# MySQL 版历史存储：自动建表，自动 SELECT / INSERT 消息
from langchain_community.chat_message_histories import SQLChatMessageHistory

# ChatPromptTemplate：构造带角色的对话式提示词
# MessagesPlaceholder：在提示词里留一个"插槽"，运行时被历史消息列表填满
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

# 本地 Ollama 模型客户端
from langchain_ollama import ChatOllama

# 模型对象：qwen3.5:4b 跑在本机 11434 端口
model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434")


# 用 MessagesPlaceholder 在提示词里给历史消息留位置
prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个有帮助的AI助手。"),           # 系统消息：设定模型身份
    MessagesPlaceholder(variable_name="history"),   # 历史插槽，键名 history
    ("human", "{input}"),                           # 本轮用户输入，键名 input
])

# 基础链：提示词 → 模型（此时还没有记忆能力，{history} 无人填充）
chain = prompt | model


def get_session_history(session_id: str):
    """给一个 session_id，返回该会话的历史存储对象；读历史、写历史都靠它"""
    return SQLChatMessageHistory(
            session_id=session_id,  # 会话 ID：同一个 id 共用同一份历史
            # 数据库连接串；密码里的 @ 必须转义成 %40，否则会被当成主机分隔符
            connection="mysql+pymysql://root:20010212fF%40@127.0.0.1:3306/langchain_chat",
        )


# 给基础链套上记忆功能：调用前读历史填插槽，调用后把本轮两条消息写库
chain_with_history = RunnableWithMessageHistory(
    chain,                        # 被包装的链
    get_session_history,          # 历史存储工厂函数：按 session_id 取历史
    input_messages_key="input",   # 输入字典里哪一项是本轮用户消息（对应模板的 {input}）
    history_messages_key="history",  # 历史消息填进哪个插槽（对应 MessagesPlaceholder）
)


# 第 1 轮：会话 user-001，告诉模型名字；模型回复后，human + ai 两条自动写入 MySQL
# config 里的 session_id 决定"用哪个会话的历史桶"
res = chain_with_history.invoke({"input": "我叫张三"}, config={"configurable": {"session_id": "user-001"}})

print(res.content)  # 打印模型回答的正文（res 是 AIMessage，正文在 .content）


# 第 2 轮：故意换成 user-002，是一个全新的空历史，模型不知道"张三"是谁
res2 = chain_with_history.invoke({"input": "我叫什么？"}, config={"configurable": {"session_id": "user-002"}})

print(res2.content)  # 预期输出：无法得知（因为 user-002 的历史是空的）
