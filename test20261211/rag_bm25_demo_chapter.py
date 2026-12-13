# -*- coding: utf-8 -*-
"""
BM25 版 RAG 检索演示 —— 按章节切分版（请和 rag_bm25_demo.py 对照着看）

和原版唯一的区别在「第 3 步：切分」：

    原版 rag_bm25_demo.py
        loader 用 mode="paged"  -> 整篇压成 1 个 Document
        直接 500/75 递归切      -> 7 块，章节标题被切到上一块末尾，边界和章节无关

    本版 rag_bm25_demo_chapter.py
        loader 用 mode="elements"      -> 53 个段落（每个带 style_name）
        先按 style_name == "Heading 1" 分组   -> 10 个章节 + 1 个前言
        再在每个章节内部 500/75 递归切        -> 一章一块，短章不切
        每个 chunk 的 metadata 里写入 chapter  -> 检索命中后能知道出自哪一章

用法：
    python rag_bm25_demo_chapter.py                     # 跑 4 个预设问题
    python rag_bm25_demo_chapter.py "门票多少钱"          # 问自己的问题
    python rag_bm25_demo_chapter.py --compare           # 原版 vs 本版，并排对比检索结果
"""

import os
import sys

import jieba
import jionlp as jio
from langchain_community.document_loaders import UnstructuredWordDocumentLoader
from langchain_community.retrievers import BM25Retriever
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

os.environ.setdefault("UNSTRUCTURED_DISABLE_NOTICE", "1")

DOC_PATH = r"c:\Users\33633\Desktop\model\test20261211\data\峨眉山讲解词.docx"
TOP_K = 3           # 每次检索返回几个片段
CHAPTER_STYLE = "Heading 1"  # Word 里章节标题用的样式名
MIN_CHUNK = 50      # 短于这个字数的块视为噪声，直接丢弃


# ---------------- 公共：第 1 步 解析 + 第 2 步 清洗 ----------------
def clean_text(text: str) -> str:
    """jionlp 清洗：全半角归一、去零宽字符、压缩连续空白。"""
    return jio.clean_text(text)


def load_paged() -> list[Document]:
    """原版切法用：整篇按页合并，得到 1 个 Document。"""
    return UnstructuredWordDocumentLoader(DOC_PATH, mode="paged").load()


def load_elements() -> list[Document]:
    """本版切法用：一个非空段落 = 一个 Document，metadata 里带 style_name。"""
    return UnstructuredWordDocumentLoader(DOC_PATH, mode="elements").load()


# ---------------- 第 3 步 A：原版切法（盲切） ----------------
def split_flat() -> list[Document]:
    docs = load_paged()
    cleaned = [
        Document(page_content=clean_text(d.page_content), metadata=d.metadata)
        for d in docs
    ]
    splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n", "。", "！", "？", " ", ""],
        chunk_size=500,
        chunk_overlap=75,
        length_function=len,
    )
    return splitter.split_documents(cleaned)


# ---------------- 第 3 步 B：本版切法（按章节分组） ----------------
def split_by_chapter() -> list[Document]:
    """
    两层切分：先用样式名把段落分到章节，再在章节内部按长度切。

    关键点：
      1) 用 style_name 判断标题，不用 category —— 本例 53 个元素里 37 个的
         category 都是 UncategorizedText（中文兜底值），没有区分力。
      2) 遇到新标题就 flush 上一章，保证 chunk 不会跨章合并。
      3) 章节名写进 metadata["chapter"]，让每块「自包含」。
    """
    els = load_elements()
    splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n", "。", "！", "？", " "],
        chunk_size=500,
        chunk_overlap=75,
        length_function=len,
    )

    chunks: list[Document] = []
    buffer: list[str] = []
    chapter = "前言"  # 第一个标题之前的内容归到这里

    def flush() -> None:
        if not buffer:
            return
        # 章节整体不超长时，split_text 只会返回 1 段；超长才继续按 500/75 切
        for piece in splitter.split_text("\n\n".join(buffer)):
            if len(piece) < MIN_CHUNK:
                continue  # 过滤过短块，避免纯标题/空段占用检索位
            chunks.append(
                Document(page_content=piece, metadata={"chapter": chapter})
            )
        buffer.clear()

    for el in els:
        text = clean_text(el.page_content)
        if not text.strip():
            continue
        if el.metadata.get("style_name") == CHAPTER_STYLE:
            flush()                    # 先结算上一章
            chapter = text.strip()     # 记住新章节名
        else:
            buffer.append(text)
    flush()                            # 收尾，别漏掉最后一章
    return chunks


# ---------------- 第 4 步：分词 + BM25 索引 ----------------
# 中文没有空格，先分词；再过滤纯标点和高频虚词，否则它们 IDF 接近 0
# 却仍参与打分，会把真正含答案的块挤下去。
STOPWORDS = {"的", "是", "了", "吗", "呢", "啊", "在", "和", "与", "有", "多少", "什么"}


def _is_punct(word: str) -> bool:
    return all(not ch.isalnum() for ch in word)


def chinese_tokenizer(text: str) -> list[str]:
    return [
        w for w in jieba.cut(text)
        if w.strip() and w not in STOPWORDS and not _is_punct(w)
    ]


def build_retriever(chunks: list[Document]) -> BM25Retriever:
    retriever = BM25Retriever.from_documents(chunks, preprocess_func=chinese_tokenizer)
    retriever.k = TOP_K
    return retriever


# ---------------- 第 5 步：检索并展示 ----------------
def search(retriever: BM25Retriever, chunks, question: str, label: str = "") -> None:
    query_tokens = chinese_tokenizer(question)
    scores = retriever.vectorizer.get_scores(query_tokens)
    ranking = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:TOP_K]

    if label:
        print(f"\n--- {label}（共 {len(chunks)} 块）---")
    print(f"  分词：{query_tokens}")
    for rank, idx in enumerate(ranking, start=1):
        chunk = chunks[idx]
        content = chunk.page_content.replace("\n", " ")
        hit_words = [w for w in query_tokens if w in set(chinese_tokenizer(chunk.page_content))]
        chapter = chunk.metadata.get("chapter", "（无章节信息）")
        print(f"  #{rank} 分数={scores[idx]:.3f} 长度={len(chunk.page_content)} 章节={chapter}")
        print(f"     命中词：{hit_words}")
        print(f"     内容：{content[:110]}...")


def show(retriever: BM25Retriever, chunks, question: str) -> None:
    print("\n" + "=" * 72)
    print(f"问题：{question}")
    search(retriever, chunks, question)


def main() -> None:
    compare = "--compare" in sys.argv
    args = [a for a in sys.argv[1:] if a != "--compare"]

    print("=" * 72)
    print("[1/4] 解析 -> [2/4] 清洗 -> [3/4] 按章节分组切分")
    chunks = split_by_chapter()
    print(f"     切成 {len(chunks)} 块（原版盲切是 7 块）")
    for c in chunks:
        print(f"       [{c.metadata['chapter'][:14]:<16}] {len(c.page_content):>3} 字")

    print("\n[4/4] 分词并建立 BM25 索引")
    retriever = build_retriever(chunks)
    print(f"     索引完成，共 {len(chunks)} 篇文档")

    questions = args or [
        "金顶海拔是多少米？",
        "旺季门票多少钱？淡季呢？",
        "金顶索道往返票价是多少？",
        "山上的猴子可以投喂吗？",
    ]

    if compare:
        print("\n" + "#" * 72)
        print("# 对照模式：同一个问题，两种切法的 top1 并排看")
        print("#" * 72)
        flat_chunks = split_flat()
        flat_retriever = build_retriever(flat_chunks)
        for q in questions:
            print("\n" + "=" * 72)
            print(f"问题：{q}")
            search(flat_retriever, flat_chunks, q, label="原版：paged 盲切")
            search(retriever, chunks, q, label="本版：按 Heading 1 分章切")
    else:
        for q in questions:
            show(retriever, chunks, q)

    print("\n" + "=" * 72)
    print("观察点：本版每块都带章节名，命中的块本身就说明了它的上下文；")
    print("        原版盲切会把「五、门票与主要消费」这类标题切到上一块末尾，")
    print("        于是问票价时可能命中一个只有标题、没有价格的块。")


if __name__ == "__main__":
    main()
