#检索向量数据库的内容

import os
from dotenv import load_dotenv
load_dotenv("/teacher_data/wtb/教学文档/大模型教学文档/.env")
from langchain_milvus import Milvus

from langchain_ollama import OllamaEmbeddings

from langchain.tools import tool

from langchain_core.tools.retriever import create_retriever_tool

from langchain_openai import ChatOpenAI


from langchain.agents import create_agent
embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://192.168.1.105:11434")

llm = ChatOpenAI(model="deepseek-flash",api_key=os.getenv("API_KEY"),base_url="https://api.deepseek.com")


vector = Milvus(
    embedding_function=embeddings,
    connection_args={
        "uri": "http://192.168.2.197:19530"
    },
    collection_name="travel_knowledge_base"

)


retriever = vector.as_retriever(search_kwargs={"k": 2})


res = retriever.invoke("峨眉山有哪些景点？")


retriever_tool = create_retriever_tool(
    retriever,
    name="travel_knowledge_base",
    description="当你搜索旅游相关的知识的时候你就可以调用该工具查询旅游知识库"
)


agnent = create_agent(
    tools=[retriever_tool],
    model=llm,
)


res = agnent.invoke({"messages": [("user", "峨眉山有哪些景点？")]})

print(res)








