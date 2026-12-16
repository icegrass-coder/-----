#rerank
# 使用 LangChain 的包装类构建重排序器
# pip install sentence-transformers -i https://mirrors.aliyun.com/pypi/simple/


import os
os.environ['HF_ENDPOINT'] = 'https://hf-mirror.com'
os.environ["HF_HUB_OFFLINE"] = "1"

from langchain_classic.retrievers import MultiQueryRetriever

 
from langchain_ollama import ChatOllama,OllamaEmbeddings

from  langchain_openai import ChatOpenAI


from langchain_milvus import BM25BuiltInFunction, Milvus

from langchain_core.prompts import PromptTemplate

llm = ChatOpenAI(model="qwen3.8-flash-next-iq3_s",base_url="http://192.168.1.105:8971/v1",api_key="123")


embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://192.168.1.105:11434")

vectorstore = Milvus(
    embedding_function=embeddings,
    connection_args={
        "uri": "http://192.168.1.105:19530"
    },
    collection_name="car",
    builtin_function=BM25BuiltInFunction(
         analyzer_params={"type": "chinese"}
    ),
    vector_field=["dense", "sparse"]
)
#rrf
retriever = vectorstore.as_retriever(search_kwargs={
    "k":3,
    "fetch_k": 20,
    "ranker_type": "rrf",
    "ranker_params": {"k": 60}  # 设置k=60，表示只考虑前60个召回结果
})



multi_query_retriever = MultiQueryRetriever.from_llm(
    retriever=retriever,
    llm=llm,
    prompt = PromptTemplate(
            input_variables=["question"],
            template="""你是一个专业的问题改写助手。请为下面的问题生成4个不同的改写版本，
        每个版本应该：
        - 从不同角度表达相同的意图
        - 使用不同的关键词和表达方式
        - 保持问题的核心含义

        每个问题单独一行，不要编号。

        原始问题: {question}

        改写后的问题:""")
)

# res = multi_query_retriever.invoke("指示灯亮了怎么解决?")

# print(res)

from langchain_community.cross_encoders import HuggingFaceCrossEncoder


from langchain_classic.retrievers.document_compressors import CrossEncoderReranker


from langchain_classic.retrievers import ContextualCompressionRetriever


model = HuggingFaceCrossEncoder(model_name="BAAI/bge-reranker-large")


compressor = CrossEncoderReranker(model=model, top_n=3)


compression_retriever = ContextualCompressionRetriever(
    base_compressor=compressor,
    base_retriever=multi_query_retriever
)


print(compression_retriever.invoke("指示灯亮了怎么解决?"))












