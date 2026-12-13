# -*- coding: utf-8 -*-
"""
Milvus 向量存储最小演示：存 6 句话，再用一句问题查回来。

对应教材 RAG2.ipynb 的 cell 37（那边用 Chroma），这里换成 Milvus，其余思路完全一致：
    文本 -> embedding -> 写入 Milvus -> 查询向量 -> top-k 近邻

前置：
    1) Milvus 已在 19530 端口运行    （cd test20261211/milvus-standalone && docker compose up -d）
    2) ollama 已 pull qwen3-embedding:0.6b

用法：python test20261211/milvus_demo_store.py
"""

from langchain_core.documents import Document
from langchain_milvus import Milvus
from langchain_ollama import OllamaEmbeddings

URI = "http://127.0.0.1:19530"          # Milvus 服务地址（不再是 192.168.x.x）
COLLECTION = "demo_text"                 # 类比关系库里的“表名”
DROP_OLD = True                          # 每次重跑先删旧集合，避免重复入库

# 第 1 步：准备向量化模型（必须是 1024 维的同一个模型，建库和查询都要一致）
embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b", base_url="http://127.0.0.1:11434")

# 第 2 步：准备数据（这里不做切分，每句话就是一个 chunk）
texts = [
    "小明喜欢吃苹果",
    "小红喜欢吃榴莲",
    "小明的女朋友是小丽",
    "王老师是一个好老师",
    "小李喜欢吃香蕉",
    "小王的男朋友是大帅哥",
]

# 第 3 步：一次性完成 —— 向量化 -> 建集合 -> 建索引 -> 写入
docs = [Document(page_content=t, metadata={"source": "demo"}) for t in texts]
db = Milvus.from_documents(
    documents=docs,
    embedding=embeddings,
    connection_args={"uri": URI},
    collection_name=COLLECTION,
    drop_old=DROP_OLD,
    # 默认索引是 AUTOINDEX + L2（欧氏距离，越小越近）。文本检索统一用 COSINE，这里显式指定
    index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"},
)
print(f"已写入 {len(texts)} 条到集合 {COLLECTION}\n")

# 第 4 步：查询（COSINE = 相似度，越大越相似；若用默认 L2 则相反）
for query in ["谁是老师", "谁爱吃水果"]:
    print(f"问题：{query}")
    hits = db.similarity_search_with_score(
        query, k=3, param={"metric_type": "COSINE"}
    )
    for doc, score in hits:
        print(f"   similarity={score:.4f}  {doc.page_content}")
    print()
