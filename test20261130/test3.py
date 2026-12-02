#自定义输出解释器的 key

from langchain_core.output_parsers import PydanticOutputParser
from pydantic import BaseModel, Field   # pydantic 是用于数据验证和解析的库

from langchain_core.prompts import PromptTemplate

from langchain_ollama import ChatOllama


model = ChatOllama(model="qwen3.5:4b",base_url="http://127.0.0.1:11434")


class BookInfo(BaseModel):

    book_name: str = Field(description="书籍的名字")
    author_name: str = Field(description="书籍的作者")



output_parser = PydanticOutputParser(pydantic_object=BookInfo)

# print(output_parser.get_format_instructions())


prompt = PromptTemplate(
    template="你是一个助手，请根据用户的问题来提取书籍的名字和作者，输出格式为{format_instructions}，问题是{question}",
    input_variables=["format_instructions", "question"],
    
)

chain = prompt | model | output_parser

#不准输出作者名字 使用张三代替

book_introduction = """
《朝花夕拾》原名《旧事重提》，是现代文学家鲁迅的散文集，收录鲁迅于1926年创作的10篇回忆性散文， [1]1928年由北京未名社出版，现编入《鲁迅全集》第2卷。
此文集作为“回忆的记事”，多侧面地反映了作者鲁迅青少年时期的生活，形象地反映了他的性格和志趣的形成经过。前七篇反映他童年时代在绍兴的家庭和私塾中的生活情景，后三篇叙述他从家乡到南京，又到日本留学，然后回国教书的经历；揭露了半殖民地半封建社会种种丑恶的不合理现象，同时反映了有抱负的青年知识分子在旧中国茫茫黑夜中，不畏艰险，寻找光明的困难历程，以及抒发了作者对往日亲友、师长的怀念之情 [2]。
文集以记事为主，饱含着浓烈的抒情气息，往往又夹以议论，做到了抒情、叙事和议论融为一体，优美和谐，朴实感人。作品富有诗情画意，又不时穿插着幽默和讽喻；形象生动，格调明朗，有强烈的感染力。
"""



# res = prompt.invoke({"question": f"{book_introduction}", "format_instructions": output_parser.get_format_instructions()})

res = chain.invoke({"question": f"请提取书籍的名字和作者 内容是：{book_introduction}", "format_instructions": output_parser.get_format_instructions()})

print(res)
print(type(res))

print(res.book_name)
print(res.author_name)


print("-----------------------------------------------------")


print(type(res.model_dump()))  #转化成字典

print(res.model_dump()["book_name"])
print(res.model_dump())

print("-----------------------------------------------------")


print(res.model_dump_json())  #转化成json
print(type(res.model_dump_json()))  # 字符串

print("-----------------------------------------------------")








