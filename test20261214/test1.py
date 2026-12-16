from langchain_milvus import Milvus, BM25BuiltInFunction

from langchain_ollama import OllamaEmbeddings


embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://192.168.1.105:11434")


vectorstore = Milvus(
    embedding_function=embeddings,
    connection_args={
        "uri": "http://192.168.1.105:19530"
    },
    collection_name="car_info",
    builtin_function=BM25BuiltInFunction,
    vector_field=["dense", "sparse"]
)


#weighted
retriever = vectorstore.as_retriever(
                                    search_kwargs={
                                    "k": 2,
                                    "fetch_k": 20,
                                    "ranker_type": "weighted",
                                    "ranker_params": {"weights": [0.6, 0.4]}}

                                    )


#rrf
retriever = vectorstore.as_retriever(search_kwargs={
    "k":3,
    "fetch_k": 20,
    "ranker_type": "rrf",
    "ranker_params": {"k": 60}  # 设置k=60，表示只考虑前60个召回结果
})
