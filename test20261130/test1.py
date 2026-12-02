from langchain_ollama import ChatOllama


from langchain_core.prompts import PromptTemplate


model = ChatOllama(model="qwen3.5:4b",base_url="http://127.0.0.1:11434")


prompt = PromptTemplate(
    template="What is the capital of {country}?",
    input_variables=["country"]
)




# res = model.invoke(prompt.invoke({"country": "France"}))


chain = prompt | model


res = chain.invoke({"country": "France"})

print(res)