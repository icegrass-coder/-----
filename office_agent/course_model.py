"""统一模型入口。配置在启动时读取，修改 .env 后重启。"""
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values

_config = dotenv_values(Path(__file__).with_name(".env"), encoding="utf-8-sig")
PROVIDER = (_config.get("MODEL_PROVIDER", "ollama") or "").strip().lower()
MODEL = (_config.get("OLLAMA_MODEL", "qwen3.5:4b") if PROVIDER == "ollama"
         else _config.get("CLOUD_MODEL_NAME")) or ""
LABEL = {"ollama": "本地 Ollama", "cloud": "云端模型"}.get(PROVIDER, "配置异常")
SYSTEM = "你是田周的中文办公助手。简短回答。只提供建议和草稿，不能声称已操作钉钉。"


class ModelError(Exception):
    """可以安全返回给聊天用户的错误提示。"""


@lru_cache(maxsize=1)
def course_model():
    """返回 LangChain 聊天模型，后续可直接传给 create_deep_agent。"""
    if PROVIDER == "ollama":
        from langchain_ollama import ChatOllama

        url = _config.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
        if not MODEL or urlsplit(url or "").hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ModelError("请配置本机 OLLAMA_BASE_URL 和 OLLAMA_MODEL。")
        return ChatOllama(
            model=MODEL, base_url=url, temperature=0, reasoning=False,
            num_ctx=4096, num_predict=384,
            client_kwargs={"timeout": 180, "trust_env": False, "follow_redirects": False},
        )
    if PROVIDER == "cloud":
        from langchain_openai import ChatOpenAI

        url, key = _config.get("CLOUD_BASE_URL"), _config.get("CLOUD_API_KEY")
        if not MODEL or not url or not key:
            raise ModelError("云端模式需要 CLOUD_MODEL_NAME、CLOUD_BASE_URL 和 CLOUD_API_KEY。")
        endpoint = urlsplit(url)
        if endpoint.scheme != "https" or not endpoint.hostname or endpoint.username or endpoint.query or endpoint.fragment:
            raise ModelError("CLOUD_BASE_URL 应为可信服务商的 HTTPS 基础地址。")
        return ChatOpenAI(
            model=MODEL, base_url=url, api_key=key,
            use_responses_api=False, timeout=90, max_retries=0,
        )
    raise ModelError("MODEL_PROVIDER 只能填写 ollama 或 cloud。")


def chat_message(question, tools=None, *, history=()):
    """两种模型返回同一种格式，保持第五课的调用方式。"""
    try:
        model = course_model()
        if tools:
            model = model.bind_tools(tools)
        reply = model.invoke([("system", SYSTEM), *history, ("human", question)])
    except ModelError:
        raise
    except Exception as error:
        # 不向钉钉转发 SDK 原始错误、请求内容或密钥。
        hint = "检查 Ollama 服务和模型名称" if PROVIDER == "ollama" else "检查服务地址、模型名、额度及密钥"
        raise ModelError(f"{LABEL}调用失败（{type(error).__name__}），请{hint}。") from None
    calls = [{"function": {"name": call["name"], "arguments": call["args"]}}
             for call in reply.tool_calls]
    return {"role": "assistant", "content": reply.text, "tool_calls": calls}


def ask(question, *, history=()):
    answer = chat_message(question, history=history)["content"].strip()
    if not answer:
        raise ModelError(f"{LABEL}未返回正文。")
    return answer


if __name__ == "__main__":
    print(f"当前使用 {LABEL} / {MODEL}")
    prompt = input("请输入问题（回车使用示例）：").strip() or "用一句话解释什么是消息队列。"
    try:
        print(ask(prompt))
    except ModelError as error:
        raise SystemExit(str(error))
