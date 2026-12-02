#大模型的记忆 RunnableWithMessageHistory   持久化  Mysql



from langchain_core.runnables.history import RunnableWithMessageHistory


from langchain_core.chat_history import InMemoryChatMessageHistory  


from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from langchain_ollama import ChatOllama

model = ChatOllama(model="qwen3.5:4b",base_url="http://127.0.0.1:11434")


#1. 构建一个字典

store = {}


def get_session_history(session_id: str):
    if session_id not in store:
        store[session_id] = InMemoryChatMessageHistory()
    return store[session_id]
#

#2. prompt 里用 MessagesPlaceholder 放历史消息

prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个有帮助的AI助手。"),
    MessagesPlaceholder(variable_name="history"),
    ("human", "{input}"),
])


chain = prompt | model

 