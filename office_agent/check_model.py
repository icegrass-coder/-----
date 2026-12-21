"""向当前模型发送两次请求，只验证工具参数，不写入钉钉。"""
from course_model import LABEL, MODEL, ask, chat_message

draft_tool = {
    "type": "function",
    "function": {
        "name": "draft_todo",
        "description": "提取待办标题，只生成草稿。",
        "parameters": {
            "type": "object",
            "properties": {"title": {"type": "string"}},
            "required": ["title"],
        },
    },
}

if __name__ == "__main__":
    print(f"测试 {LABEL} / {MODEL}")
    print(ask("请用中文一句话解释消息队列。"))
    message = chat_message("请调用工具起草一条待办，标题严格使用「学习 Redis」。", [draft_tool])
    calls = message.get("tool_calls") or []
    if len(calls) != 1:
        raise SystemExit("未得到单个工具调用。")
    fn = calls[0]["function"]
    print("模型建议调用（未执行）", fn)
    if fn["name"] != "draft_todo" or fn["arguments"] != {"title": "学习 Redis"}:
        raise SystemExit("工具名或参数与预期不符。")
