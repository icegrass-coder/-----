from langchain_ollama import ChatOllama
import os
import openai
import langchain

#本地模型
model = ChatOllama(model="qwen3.5:4b",base_url="http://localhost:11434")

res = model.invoke("你是谁")
print(res)


