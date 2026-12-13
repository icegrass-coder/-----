# -*- coding: utf-8 -*-
"""
峨眉山讲解词 -> Milvus 全量入库 + 两种切分方式的检索对照

两个集合（同一份文档、同一套 embedding，只有切分方式不同）：
    travel_knowledge_base          盲切（paged 整篇 -> 500/75 递归切）   —— 对齐教材命名
    travel_knowledge_base_chapter  按 Heading 1 分章后再章内 500/75 切

用法：
    python test20261211/rag_milvus_demo.py                # 4 个预设问题对照
    python test20261211/rag_milvus_demo.py "门票多少钱"    # 自己的问题
    python test20261211/rag_milvus_demo.py --rebuild      # 强制重建两个集合
"""

import sys
from pathlib import Path

from langchain_community.document_loaders import UnstructuredWordDocumentLoader
from langchain_core.documents import Document
from langchain_milvus import Milvus
from langchain_ollama import OllamaEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter

DOC = str(Path(__file__).parent / "data" / "峨眉山讲解词.docx")
URI = "http://127.0.0.1:19530"
COL_PAGED = "travel_knowledge_base"
COL_CHAPTER = "travel_knowledge_base_chapter"
K = 2

embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b", base_url="http://127.0.0.1:11434")

splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " "],
    chunk_size=500,
    chunk_overlap=75,
)


def split_paged() -> list[Document]:
    """盲切：整篇当一个 Document，纯按字符数和标点切，不认识标题。"""
    docs = UnstructuredWordDocumentLoader(DOC, mode="paged").load()
    # unstructured 的 metadata 里有 languages（list）等非标量字段，Milvus 建 schema 时会报错，
    # 只保留字符串字段
    safe = [
        Document(page_content=d.page_content, metadata={"source": Path(d.metadata["source"]).name})
        for d in docs
    ]
    return splitter.split_documents(safe)


def split_chapter() -> list[Document]:
    """章节切分：先按 Heading 1 分组，再组内递归切，章节名写进 metadata。"""
    els = UnstructuredWordDocumentLoader(DOC, mode="elements").load()

    chunks, buf, chapter = [], [], "前言"

    def flush():
        if not buf:
            return
        for piece in splitter.split_text("\n\n".join(buf)):
            if len(piece) >= 50:                       # 过滤过短块
                chunks.append(Document(page_content=piece, metadata={"chapter": chapter}))
        buf.clear()

    for el in els:
        if el.metadata.get("style_name") == "Heading 1":
            flush()
            chapter = el.page_content
        else:
            buf.append(el.page_content)
    flush()
    return chunks


def build(chunks: list[Document], collection: str) -> Milvus:
    return Milvus.from_documents(
        documents=chunks,
        embedding=embeddings,
        connection_args={"uri": URI},
        collection_name=collection,
        drop_old=True,
        index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"},
    )


def show(db: Milvus, tag: str, query: str):
    print(f"  【{tag}】top{K}")
    for doc, score in db.similarity_search_with_score(
        query, k=K, param={"metric_type": "COSINE"}
    ):
        head = doc.page_content[:60].replace("\n", " ")
        src = doc.metadata.get("chapter", "-")
        print(f"    {score:.4f} [{src}] {head}…")


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]

    print("加载文档 + 切分 …")
    paged = split_paged()
    chapter = split_chapter()
    print(f"  盲切     : {len(paged):2d} 块  长度 {[len(d.page_content) for d in paged]}")
    print(f"  章节切分 : {len(chapter):2d} 块  长度 {[len(d.page_content) for d in chapter]}")

    print("\n向量化并写入 Milvus …")
    db_paged = build(paged, COL_PAGED)
    db_chapter = build(chapter, COL_CHAPTER)
    print(f"  {COL_PAGED}: {len(paged)} 条  |  {COL_CHAPTER}: {len(chapter)} 条")

    questions = args or [
        "旺季门票多少钱？淡季呢？",
        "山上的猴子可以投喂吗？",
        "金顶海拔是多少米？",
        "进门需要花多少钱才能进去？",      # 同义改写：不含“门票”二字，用来对比语义检索
    ]
    for q in questions:
        print(f"\n问题：{q}")
        show(db_paged, "盲切    ", q)
        show(db_chapter, "章节切分", q)
        print()


if __name__ == "__main__":
    main()
