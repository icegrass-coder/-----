#消息类型

from langchain.messages import HumanMessage, AIMessage, SystemMessage

from langchain_ollama import ChatOllama

model = ChatOllama(model="qwen3.5:4b",
                   base_url="http://localhost:11434",
                   temperature=1.2,
                   top_p=0.9,
                   reasoning=False,  # 关闭思考模式，等价于 enable_thinking=False
                   num_ctx=16384,  # 上下文窗口，默认只有 4096
                   )


#构建发给模型的内容 使用消息列表
messages = [
  {"role": "system", "content": """你是一个聊天助手，你的语言风格很幽默，可以参考郭德纲的语言风格，可以适当使用网络流行语"""}  
]


while True:
    user_input = input("请输入：")
    messages.append(HumanMessage(content=user_input))
    res = model.invoke(messages)
    messages.append(res)
    print(res.content)
    print("--------------------------------")