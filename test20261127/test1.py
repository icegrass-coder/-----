#模型调用


from langchain_ollama import ChatOllama

model = ChatOllama(model="qwen3.5:4b",
                   base_url="http://localhost:11434",
                   temperature=1.2,
                   top_p=0.9,
                   reasoning=True,  # 关闭思考模式，等价于 enable_thinking=False
                   num_ctx=16384,  # 上下文窗口，默认只有 4096，思考过程会把它占满导致没有答案
                   )

# top_p,temperature, 控制输出的随机性的参数。  

prompt = """

样例/背景/上下文：
心安身自安，身安室自宽。
心与身俱安，何事能相干。
谁谓一身小，其安若泰山。
谁谓一室小，宽如天地间。

用户输入：请帮我写一首诗，主题是大雾，风格类似于李白

输出格式：必须以json格式输出，输出格式为：
{
    "诗句": "诗句",
    "解释": "解释",
    "出处": "出处",
    "赏析": "赏析"
}
"""

res = model.invoke(prompt)
print(res.content)