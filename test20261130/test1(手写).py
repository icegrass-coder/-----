
# -*- coding: utf-8 -*-
from langchain_ollama import ChatOllama
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import JsonOutputParser

# 1. 模型：本地 Ollama 服务
model = ChatOllama(
    model="qwen3.5:4b",
    base_url="http://127.0.0.1:11434",
)

# 2. 输出解析器：把模型回答解析成 Python dict
parser = JsonOutputParser()
in_format_instructions = parser.get_format_instructions()

# 3. 提示词模板：占位符 + 变量声明
prompt = PromptTemplate(
    template=(
        "你是一个天气助手，请根据用户的问题来回答天气情况，"
        "输出格式为{format_instructions}，问题是{question}"
    ),
    input_variables=["format_instructions", "question"],
)

# 4. 用 | 组装链（LCEL）：prompt -> model -> parser
chain = prompt | model | parser

# 5. 调用：字典里的 key 必须和模板变量名一致
res = chain.invoke(
    {
        "question": "成都今天25摄氏度，在下雨",
        "format_instructions": in_format_instructions,
    }
)

print(res)        # {'city': '成都', 'temperature': 25, 'weather': '下雨', ...}
print(type(res))  # <class 'dict'>
