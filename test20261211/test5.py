from langchain_milvus import Milvus,BM25BuiltInFunction
from langchain_ollama import OllamaEmbeddings

from langchain_text_splitters import RecursiveCharacterTextSplitter


from langchain_community.document_loaders import PyMuPDFLoader
from langchain_core.embeddings import OllamaEmbeddings

embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://192.168.1.105:11434")


loader = PyMuPDFLoader(r"/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/data/car_info.pdf")
documents = loader.load()

text_splitter = RecursiveCharacterTextSplitter(
    chunk_size=500,
    chunk_overlap=70,
    separators=["\n\n", "\n", "。", "！", "？", " ", ""]
)

chunks = text_splitter.split_documents(documents)


vectorstore = Milvus.from_documents(
    documents=chunks,
    embedding=embeddings,
    builtin_function=BM25BuiltInFunction(
        analyzer_params={"type": "chinese"}
    ),
    vector_field=["dense", "sparse"],
    connection_args={
        "uri": "http://192.168.1.105:19530"
    },
    collection_name="car_info",
    drop_old=False,
    )



