from langchain_community.retrievers import BM25Retriever

from langchain_community.document_loaders import PyMuPDFLoader

from langchain_text_splitters import RecursiveCharacterTextSplitter

import jieba

loader = PyMuPDFLoader("/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/data/car_info.pdf")
documents = loader.load()

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=70,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)
chunks = text_splitter.split_documents(documents)


#定一个一个分词函数，用于分词
def chinese_tokenizer(text: str):
    return [word for word in jieba.cut(text) if word.strip()]



bm25_retriever = BM25Retriever.from_documents(chunks,preprocess_func=chinese_tokenizer)

res = bm25_retriever.invoke("汽车车顶行李架最大载荷是多少？")
print(res)











