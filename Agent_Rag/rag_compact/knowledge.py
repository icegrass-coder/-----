"""复用 test20261211 的章节切分、中文 BM25 和 COSINE Top 3。"""
from pathlib import Path

from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings

ROOT = Path(__file__).resolve().parents[1]
OLLAMA = "http://127.0.0.1:11434"
URI = "http://127.0.0.1:19530"
COLLECTION = "travel_knowledge_base_chapter"
EMBED = "qwen3-embedding:0.6b"


def chapters():
    from docx import Document as Word
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        separators=["\n\n", "\n", "。", "！", "？", " ", ""],
        chunk_size=500, chunk_overlap=75,
    )
    groups = {"前言": []}
    for p in Word(ROOT / "data" / "峨眉山讲解词.docx").paragraphs:
        if p.style.name == "Heading 1":
            groups[p.text.strip()] = []
        elif p.text.strip():
            groups[next(reversed(groups))].append(p.text.strip())
    return [Document(page_content=piece, metadata={"chapter": title})
            for title, body in groups.items()
            for piece in splitter.split_text("\n\n".join(body)) if len(piece) >= 50]


def tokenize(text):
    import jieba
    stop = set("的是了吗呢啊在和与有") | {"多少", "什么"}
    return [w for w in jieba.cut(text) if w not in stop and any(c.isalnum() for c in w)]


def make_search(backend):
    """返回 query -> [(Document, score)]。Milvus 仅查询原集合。"""
    if backend == "milvus":
        from pymilvus import MilvusClient
        from langchain_milvus import Milvus
        client = MilvusClient(uri=URI, timeout=5)
        try:
            if not client.has_collection(COLLECTION):
                raise ValueError(f"缺少集合 {COLLECTION}，可改用 --backend local")
        finally:
            client.close()
        db = Milvus(embedding_function=OllamaEmbeddings(model=EMBED, base_url=OLLAMA, client_kwargs={"trust_env": False}),
                    connection_args={"uri": URI}, collection_name=COLLECTION)
        return lambda q: db.similarity_search_with_score(q, k=3, param={"metric_type": "COSINE"})

    docs = chapters()
    if backend == "bm25":
        from rank_bm25 import BM25Okapi
        index = BM25Okapi([tokenize(d.page_content) for d in docs])

        def search(query):
            scores = index.get_scores(tokenize(query))
            return sorted([(d, float(s)) for d, s in zip(docs, scores) if s > 0],
                          key=lambda x: -x[1])[:3]
        return search

    # 十个章节可直接在内存中精确计算余弦相似度，无需启动 Docker。
    from langchain_core.vectorstores import InMemoryVectorStore
    db = InMemoryVectorStore(OllamaEmbeddings(model=EMBED, base_url=OLLAMA, client_kwargs={"trust_env": False}))
    db.add_documents(docs)
    return lambda q: db.similarity_search_with_score(q, k=3)


def render(hits):
    return "\n\n".join(f"【{d.metadata.get('chapter', '未知章节')}】\n{d.page_content}"
                       for d, _ in hits) or "资料中没有相关内容"


