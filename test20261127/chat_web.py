# 本地聊天网页版：FastAPI + 本地 Ollama(qwen3.5:4b)
# 提示词结构参考 test3.py：system 设定人设，MessagesPlaceholder 放历史，human 放当前输入

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from langchain.messages import HumanMessage
from langchain_ollama import ChatOllama

app = FastAPI(title="本地聊天")

model = ChatOllama(model="qwen3.5:4b",
                   base_url="http://localhost:11434",
                   temperature=1.2,
                   top_p=0.9,
                   reasoning=False,  # 关闭思考模式
                   num_ctx=16384,  # 上下文窗口，默认 4096 容易截断
                   )

prompt = ChatPromptTemplate.from_messages([
    ("system", "你是一个{job}助手，你的语言风格很幽默，可以参考郭德纲的语言风格，可以适当使用网络流行语。"),
    MessagesPlaceholder(variable_name="chat_history"),
    ("human", "用户输入：{user_input}"),
])

# 每个用户一个历史列表，保存在内存里，重启服务就清空
histories: dict[str, list] = {}


class ChatRequest(BaseModel):
    user_id: str
    message: str


class ChatResponse(BaseModel):
    reply: str


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE


@app.post("/api/chat")
def chat(req: ChatRequest) -> ChatResponse:
    message = req.message.strip()
    if not message:
        raise HTTPException(status_code=400, detail="消息不能为空")

    user_id = req.user_id.strip() or "default"
    history = histories.setdefault(user_id, [])

    prompt_value = prompt.invoke({
        "job": "聊天",
        "user_input": message,
        "chat_history": history,
    })
    history.append(HumanMessage(content=message))
    res = model.invoke(prompt_value)
    history.append(res)
    return ChatResponse(reply=res.content)


PAGE = """<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>本地聊天 - Qwen3.5</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: #f5f6f8;
    color: #171717;
    font-family: system-ui, -apple-system, "PingFang SC", "Microsoft YaHei", sans-serif;
  }
  .app {
    max-width: 760px;
    height: 100vh;
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    background: #fff;
    border-left: 1px solid #e5e7eb;
    border-right: 1px solid #e5e7eb;
  }
  header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 14px 18px;
    border-bottom: 1px solid #e5e7eb;
  }
  header h1 { font-size: 16px; margin: 0; font-weight: 600; }
  header input {
    width: 110px;
    padding: 6px 10px;
    font-size: 14px;
    border: 1px solid #d1d5db;
    border-radius: 8px;
    outline: none;
  }
  header input:focus { border-color: #0fdc78; }
  #chat {
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 18px;
  }
  .msg {
    max-width: 78%;
    padding: 10px 14px;
    border-radius: 12px;
    font-size: 15px;
    line-height: 1.65;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .bot { align-self: flex-start; background: #f3f4f6; border: 1px solid #e5e7eb; }
  .user { align-self: flex-end; background: #0fdc78; color: #04361f; }
  .pending { color: #6b7280; }
  form {
    display: flex;
    gap: 10px;
    padding: 14px 18px 18px;
    border-top: 1px solid #e5e7eb;
  }
  textarea {
    flex: 1;
    resize: none;
    max-height: 140px;
    padding: 10px 12px;
    font: inherit;
    border: 1px solid #d1d5db;
    border-radius: 10px;
    outline: none;
  }
  textarea:focus { border-color: #0fdc78; }
  button {
    padding: 0 20px;
    font: inherit;
    font-weight: 500;
    color: #04361f;
    background: #0fdc78;
    border: none;
    border-radius: 10px;
    cursor: pointer;
  }
  button:disabled { opacity: .5; cursor: not-allowed; }
</style>
</head>
<body>
<div class="app">
  <header>
    <h1>本地聊天</h1>
    <input id="uid" value="123" title="用户ID" placeholder="用户ID">
  </header>
  <main id="chat"></main>
  <form id="form">
    <textarea id="text" rows="1" placeholder="输入消息，Enter 发送，Shift+Enter 换行"></textarea>
    <button id="send" type="submit">发送</button>
  </form>
</div>
<script>
  const chatEl = document.getElementById('chat');
  const form = document.getElementById('form');
  const textEl = document.getElementById('text');
  const uidEl = document.getElementById('uid');
  const sendBtn = document.getElementById('send');
  let busy = false;

  function addMsg(text, role) {
    const div = document.createElement('div');
    div.className = 'msg ' + role;
    div.textContent = text;
    chatEl.appendChild(div);
    chatEl.scrollTop = chatEl.scrollHeight;
    return div;
  }

  addMsg('你好，我是郭德纲风格的聊天助手，想聊点啥？', 'bot');

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = textEl.value.trim();
    if (!text || busy) return;

    const userId = uidEl.value.trim() || 'default';
    addMsg(text, 'user');
    textEl.value = '';
    textEl.style.height = 'auto';
    busy = true;
    sendBtn.disabled = true;

    const holder = addMsg('正在思考…', 'bot pending');
    try {
      const resp = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ user_id: userId, message: text })
      });
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      const data = await resp.json();
      holder.textContent = data.reply;
    } catch (err) {
      holder.textContent = '请求失败：' + err.message;
    } finally {
      holder.classList.remove('pending');
      busy = false;
      sendBtn.disabled = false;
      textEl.focus();
    }
  });

  textEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      form.requestSubmit();
    }
  });

  textEl.addEventListener('input', () => {
    textEl.style.height = 'auto';
    textEl.style.height = Math.min(textEl.scrollHeight, 140) + 'px';
  });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
