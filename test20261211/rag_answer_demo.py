# -*- coding: utf-8 -*-
"""
完整 RAG 的最后一段：检索 → 拼 prompt → 本地小模型生成答案

链路：
    question
      ↓ OllamaEmbeddings 向量化
      ↓ Milvus COSINE top-k 检索（复用已建好的 travel_knowledge_base_chapter）
      ↓ 把命中的 chunk 拼进 prompt
      ↓ ChatOllama(qwen3.5:4b) 生成
      ↓ 答案 + 依据章节

用法：
    python test20261211/rag_answer_demo.py                     # 预设问题
    python test20261211/rag_answer_demo.py "猴子能喂吗"         # 自己的问题
"""

import sys

from langchain_milvus import Milvus
from langchain_ollama import ChatOllama, OllamaEmbeddings

URI = "http://127.0.0.1:19530"
OLLAMA = "http://127.0.0.1:11434"
COLLECTION = "travel_knowledge_base_chapter"
TOP_K = 3

PROMPT = """你是峨眉山景区的讲解助手。请严格依据下面提供的资料回答问题。

【资料】
{context}

【问题】
{question}

要求：
1. 只使用资料里的信息，不要补充资料以外的内容；
2. 如果资料里没有答案，直接回答“资料中没有相关内容”；
3. 回答控制在 120 字以内，并在末尾用（依据：章节名）注明出处。"""


def build_db() -> Milvus:
    return Milvus(
        embedding_function=OllamaEmbeddings(model="qwen3-embedding:0.6b", base_url=OLLAMA),
        collection_name=COLLECTION,
        connection_args={"uri": URI},
    )


def answer(db: Milvus, llm: ChatOllama, question: str) -> None:
    hits = db.similarity_search_with_score(
        question, k=TOP_K, param={"metric_type": "COSINE"}
    )

    print(f"\n{'=' * 70}\n问题：{question}\n{'-' * 70}")
    print("检索到的片段：")
    for i, (doc, score) in enumerate(hits, 1):
        chapter = doc.metadata.get("chapter", "-")
        print(f"  [{i}] {score:.4f}  {chapter}  | {doc.page_content[:40]}…")

    context = "\n\n".join(
        f"[{i}]（{doc.metadata.get('chapter', '-')}）{doc.page_content}"
        for i, (doc, _) in enumerate(hits, 1)
    )
    prompt = PROMPT.format(context=context, question=question)

    reply = llm.invoke(prompt).content.strip()
    if not reply:  # 本地 4b 小模型偶尔回空，重试一次
        reply = llm.invoke(prompt + "\n\n请直接给出答案。").content.strip()

    print(f"{'-' * 70}\n答案：{reply}\n")


def main() -> None:
    db = build_db()
    llm = ChatOllama(model="qwen3.5:4b", base_url=OLLAMA, temperature=0)

    questions = sys.argv[1:] or [
        "旺季门票多少钱？淡季呢？",
        "山上的猴子可以投喂吗？",
        "金顶海拔是多少米？",
        "景区停车场怎么收费？",       # 资料里没有 → 检验会不会编
    ]
    for q in questions:
        answer(db, llm, q)


if __name__ == "__main__":
    main()
