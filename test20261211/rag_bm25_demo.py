# -*- coding: utf-8 -*-
"""
BM25 版 RAG 检索演示（纯本地，不需要 Milvus、不需要 embedding 模型）

它是 RAG 链路里「检索」这一步的最简形态：
    文档 -> 解析 -> 清洗 -> 切分 -> 建 BM25 倒排索引 -> 用问题去捞最相似的片段

和 test4.py 的区别：这里会把「为什么命中这一块」打印出来，方便观察检索过程。

用法：
    python rag_bm25_demo.py                # 跑 4 个预设问题
    python rag_bm25_demo.py "金顶海拔多少米"  # 问你自己想问的
"""

import os
import sys

import jieba
import jionlp as jio
from langchain_community.document_loaders import UnstructuredWordDocumentLoader
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

# 关掉 unstructured 的广告提示，输出干净一点
os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")

DOC_PATH = r"c:\Users\33633\Desktop\model\test20261211\data\峨眉山讲解词.docx"
TOP_K = 3  # 每次检索返回几个片段

# ---------------- 第 1 步：解析 docx ----------------
print("=" * 70)
print("[1/5] 解析文档")
docs = UnstructuredWordDocumentLoader(DOC_PATH, mode="paged").load()
total_chars = sum(len(d.page_content) for d in docs)
print(f"     {DOC_PATH}")
print(f"     共 {len(docs)} 页 / {total_chars} 字")

# ---------------- 第 2 步：中文清洗 ----------------
# jionlp 会处理多余空格、乱码字符、全半角混用等问题
print("\n[2/5] 清洗文本（jionlp.clean_text）")
cleaned = [
    Document(page_content=jio.clean_text(d.page_content), metadata=d.metadata)
    for d in docs
]
print(f"     清洗后 {sum(len(d.page_content) for d in cleaned)} 字")

# ---------------- 第 3 步：切分 ----------------
# 注意：separators 里写的是字面符号，不是正则。
# 如果要用 (?<=\。！？) 这种正则，必须同时设置 is_separator_regex=True。
print("\n[3/5] 切分文本（chunk_size=500, chunk_overlap=75）")
splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " ", ""],
    chunk_size=500,
    chunk_overlap=75,
    length_function=len,
)
chunks = splitter.split_documents(cleaned)
print(f"     切成 {len(chunks)} 块")


# ---------------- 第 4 步：建 BM25 索引 ----------------
# BM25 是关键词检索：先把文本切成词，再统计词频和稀有度。
# 中文没有空格，所以要先分词，这步交给 jieba。
#
# 但直接把 jieba 的结果丢进去会踩坑：标点（？、。）和高频虚词（是、的、多少）
# 几乎每块都有，IDF 接近 0，却仍然参与打分，反而把真正含答案的块挤下去。
# 所以这里做两件事：去掉纯标点、去掉少量停用词。
STOPWORDS = {"的", "是", "了", "吗", "呢", "啊", "在", "和", "与", "有", "多少", "什么"}


def _is_punct(word: str) -> bool:
    """判断一个词是否全是标点/符号。"""
    return all(not ch.isalnum() for ch in word)


def chinese_tokenizer(text: str) -> list[str]:
    return [
        w for w in jieba.cut(text)
        if w.strip() and w not in STOPWORDS and not _is_punct(w)
    ]


print("\n[4/5] 用 jieba 分词并建立 BM25 索引")
retriever = BM25Retriever.from_documents(chunks, preprocess_func=chinese_tokenizer)
retriever.k = TOP_K  # 每次返回前 TOP_K 个片段
print(f"     索引完成，共 {len(chunks)} 篇文档")


# ---------------- 第 5 步：检索 ----------------
def show(question: str) -> None:
    print("\n" + "=" * 70)
    print(f"问题：{question}")

    query_tokens = chinese_tokenizer(question)
    print(f"分词结果：{query_tokens}")

    # BM25Retriever 内部用 vectorizer 打分，这里直接调它，把分数打出来
    scores = retriever.vectorizer.get_scores(query_tokens)
    ranking = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:TOP_K]

    for rank, idx in enumerate(ranking, start=1):
        chunk = chunks[idx]
        content = chunk.page_content.replace("\n", " ")
        # 看这一块到底命中了问题里的哪些词，这是 BM25 的可解释之处
        chunk_tokens = set(chinese_tokenizer(chunk.page_content))
        hit_words = [w for w in query_tokens if w in chunk_tokens]

        print(f"\n  #{rank}  块 {idx}  分数={scores[idx]:.3f}  长度={len(chunk.page_content)}")
        print(f"      命中词：{hit_words}")
        print(f"      内容：{content[:160]}...")

    # 用官方 invoke 再取一次，确认和上面排序一致
    top_docs = retriever.invoke(question)
    print(f"\n  retriever.invoke() 返回 {len(top_docs)} 条，"
          f"首条与上面 #{1} 一致：{top_docs[0].page_content == chunks[ranking[0]].page_content}")


print("\n[5/5] 开始检索")
questions = sys.argv[1:] or [
    "金顶海拔是多少米？",
    "旺季门票多少钱？淡季呢？",
    "金顶索道往返票价是多少？",
    "山上的猴子可以投喂吗？",
]
for q in questions:
    show(q)

print("\n" + "=" * 70)
print("说明：BM25 只按关键词匹配打分，不理解语义。")
print("      所以问「金顶多高」能命中，但问「山顶海拔」可能就弱了——")
print("      这正是下一步要换 embedding 向量检索的原因。")
