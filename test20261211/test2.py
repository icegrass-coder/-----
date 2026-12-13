
# pip install pymilvus

# pip install langchain_milvus


# from pymilvus import MilvusClient

# client = MilvusClient(uri="http://192.168.2.197:19530")

# print(client.get_server_version())

# client.close()


#做向量数据库   存储向量数据


from langchain_milvus import Milvus
from langchain_community.document_loaders import UnstructuredWordDocumentLoader

from langchain_text_splitters import RecursiveCharacterTextSplitter

import re 

import jionlp as jio

from langchain_core.documents import Document


from langchain_ollama import OllamaEmbeddings

loader = UnstructuredWordDocumentLoader("/teacher_data/wtb/教学文档/大模型教学文档/large_model/bigmodel/data/峨眉山讲解词.docx",mode="paged")
data = loader.load()



cleaned_documents = []
for doc in data:
    cleaned_content = jio.clean_text(doc.page_content)
    cleaned_documents.append(Document(
        page_content=cleaned_content,
        metadata=doc.metadata
    ))


text_splitter = RecursiveCharacterTextSplitter(
    # 设置分隔符，这里使用 ".!?" 来匹配句子结束符号
    separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""],
    # 设置每个片段的最大长度 chunk_size 一般根据文档内容或大小来设置,
    chunk_size=500,
    # 设置每个片段之间的重叠字符数量   chunk_overlap = chunk_size * 10% 或 15%
    chunk_overlap=75,
    # 设置是否长内容优先
    length_function=len
)

split_docs = text_splitter.split_documents(cleaned_documents[:5])


embeddings = OllamaEmbeddings(model="qwen3-embedding:0.6b",base_url="http://192.168.1.105:11434")


vector= Milvus.from_documents(
    documents=split_docs,
    embedding=embeddings,
    connection_args={
        "uri": "http://192.168.2.197:19530"
    },
    collection_name="travel_knowledge_base",
    enable_dynamic_field=True

)

print("向量数据库创建成功！")




