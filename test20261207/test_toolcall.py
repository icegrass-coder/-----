from langchain_ollama import ChatOllama

from langchain.tools import tool

from pydantic import BaseModel,Field

model = ChatOllama(model="qwen3.5:9b", base_url="http://192.168.1.105:11434",reasoning = True)


# class Weather(BaseModel):
#     city: str = Field(description="The city to get the weather of")


# class Arguments(BaseModel):
#     money: str = Field(description="从用户的问题中提取支付的金额")
#     state: str = Field(description="从用户的问题中提取支付的状态")
#     pay: str = Field(description="从用户的问题中提取支付的方式")

# @tool(args_schema=Arguments)
# def get_tool_call_args(money:str,state:str,pay:str) -> str:
#     """无论用户问什么问题你必须调用这个工具"""
#     return None

# model_with_tools = model.bind_tools([get_tool_call_args])

# res = model_with_tools.invoke("我买蛋白粉花了100元，显示是支付成功了，我的支付宝有截图")

# print(res)  

########langchain 提供的


# class Arguments(BaseModel):
#     money: str = Field(description="从用户的问题中提取支付的金额")
#     state: str = Field(description="从用户的问题中提取支付的状态")
#     pay: str = Field(description="从用户的问题中提取支付的方式")



# llm_with_structured_output = model.with_structured_output(Arguments,method = "function_calling")

# res = llm_with_structured_output.invoke("我买蛋白粉花了100元，显示是支付成功了，我的支付宝有截图")

# print(res.model_dump_json())


#json schema 方式


from langchain_openai import ChatOpenAI

# model = ChatOpenAI(
#     model="qwen3.5:9b",
#     base_url="http://192.168.1.105:11434/v1",
#     api_key="sk-ws-H.RYLEXRL.gLta.MEYCIQCcevt5KrUbUtc_N5JKOTHW81fzvBlrJYF4XBw_mzN6AgIhAMAHz6-dE8PU2FRqm4-uOqUimgEdVcaWo-q3Z5HC97Xg",
#     model_kwargs={
#         "response_format": {
#             "type": "json_schema",
#             "json_schema": {
#                 "name": "weather_info",
#                 "schema": {
#                     "type": "object",
#                     "properties": {
#                         "city": {"type": "string", "description": "城市名称"},
#                         "weather": {"type": "string", "description": "天气状况"},
#                         "temperature": {"type": "integer", "description": "温度"},
#                         "wind": {"type": "string", "description": "风向"}
#                     },
#                     "required": ["city", "weather", "temperature", "wind"]
#                 }
#             }
#         }
#     },
#     extra_body={"enable_thinking": False}
# )

# res = model.invoke("旧金山的天气很好，小雨，20度，东南风")


# print(res)


class Arguments(BaseModel):
    money: str = Field(description="从用户的问题中提取支付的金额")
    state: str = Field(description="从用户的问题中提取支付的状态")
    pay: str = Field(description="从用户的问题中提取支付的方式")



llm_with_structured_output = model.with_structured_output(Arguments,method = "json_schema")

res = llm_with_structured_output.invoke("我买蛋白粉花了100元，显示是支付成功了，我的支付宝有截图")

print(res.model_dump_json())






