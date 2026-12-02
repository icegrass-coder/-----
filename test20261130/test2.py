from langchain_ollama import ChatOllama


from langchain_core.prompts import PromptTemplate


from langchain_core.output_parsers import JsonOutputParser


model = ChatOllama(model="qwen3.5:9b",base_url="http://192.168.1.105:11434")



parser = JsonOutputParser()

in_format_instructions = parser.get_format_instructions()

print(in_format_instructions)



# prompt = PromptTemplate(
#     template="你是一个天气助手，请根据用户的问题来回答天气情况，输出格式为{format_instructions}，问题是{question}",
#     input_variables=["format_instructions", "question"],
    
# )



# chain = prompt | model | parser

# res = chain.invoke({"question": "成都今天25摄氏度，在下雨", "format_instructions": in_format_instructions})
# print(res)

# print(type(res))