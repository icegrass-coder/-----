"""第八课：钉钉私聊支持多轮问答、分步拟稿与本人确认。"""
import asyncio
import signal
import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

import dingtalk_stream as ding

from bot_runtime import configure_logging, log, single_instance
from chat_memory import chat
from course_model import LABEL, MODEL, ModelError, ask
from create_todo import create_for_user
from ding_agent import handle_agent, is_duration
from get_access_token import DingError, credentials

DB = Path(__file__).with_name("processed.sqlite3")
VERSION = "0.8.0"


def claim_once(source_id):
    # 仅保存消息对应的编号。即使程序重启，重复推送也不会再次发起创建。
    with closing(sqlite3.connect(DB)) as conn, conn:
        conn.execute("CREATE TABLE IF NOT EXISTS seen (id TEXT PRIMARY KEY)")
        return conn.execute("INSERT OR IGNORE INTO seen VALUES (?)", (source_id,)).rowcount == 1


def handle_text(data, trace="-"):
    text = data["text"]["content"].strip()
    if text == "帮助":
        return (f"私聊指令：我的ID、AI 问题（仅回答）。AI 和 Agent 使用 {LABEL} / {MODEL}。\n"
                "AI 每次追问都带 AI 前缀。AI 查看记忆、AI 清空记忆。近期问答会随追问发给模型。\n"
                "Agent 学习 Redis → 再发 65 分钟 → 预览后回复 确认创建 或 取消。\n"
                "创建待办 标题 → 直接生成真实待办。")
    parts = text.split(maxsplit=1)
    is_ai = bool(parts) and parts[0].lower() == "ai"
    is_agent = ((bool(parts) and parts[0].lower() == "agent")
                or text in ("确认创建", "取消") or is_duration(text))
    if not is_agent and not is_ai and text != "我的ID" and not text.startswith("创建待办"):
        return "Hello, world!"

    # 只在组织内单聊中操作，身份来自回调，不能用聊天文字指定其他用户。
    if str(data.get("conversationType")) != "1":
        return "请单独私聊机器人使用该指令。"
    user_id = data.get("senderStaffId")
    if not user_id or (data.get("chatbotCorpId") and data["chatbotCorpId"] != data.get("senderCorpId")):
        return "未识别到本组织的用户身份，请使用内部账号。"
    key = (data.get("senderCorpId"), data.get("conversationId"), user_id)
    if is_ai:
        if len(parts) < 2:
            return "示例：AI 用一句话解释消息队列"
        try:
            answer = chat(key, parts[1], data.get("msgId"), ask, trace)
            return f"{LABEL} / {MODEL}（仅回答）\n" + answer
        except ModelError as error:
            return str(error)
    if text == "我的ID":
        return f"UserId：{user_id}"

    if not is_agent and (len(parts) != 2 or parts[0] != "创建待办"):
        return "请在指令和标题之间留空格，例如：创建待办 学习钉钉接口"
    if not data.get("msgId"):
        return "消息缺少 msgId，未创建待办。"
    source_id = uuid5(NAMESPACE_URL, f"{user_id}/{data['msgId']}").hex
    if not claim_once(source_id):
        return "本条消息已接收，不重复提交。请查看钉钉待办。"
    if is_agent:
        return handle_agent(key, text, source_id, trace)
    try:
        create_for_user(user_id, parts[1], source_id)
    except DingError as error:
        return f"{error} 请先查看钉钉待办，确认未创建后再发新消息。"
    return f"待办已创建：{parts[1]}"


class EchoTextHandler(ding.ChatbotHandler):
    async def process(self, callback: ding.CallbackMessage):
        trace = uuid4().hex[:8]
        if callback.data.get("msgtype") != "text":
            log.info("[%s] 跳过非文本消息", trace)
            return ding.AckMessage.STATUS_OK, "OK"
        log.info("[%s] 收到文本消息", trace)
        message = ding.ChatbotMessage.from_dict(callback.data)
        # requests 和 SQLite 都是同步操作，放到线程中运行。
        try:
            answer = await asyncio.to_thread(handle_text, callback.data, trace)
        except sqlite3.Error:
            answer = "本地去重记录不可用，未提交。请检查项目目录写入权限。"
        result = await asyncio.to_thread(self.reply_text, answer, message)
        if result and result.get("errcode") == 0:
            log.info("[%s] 钉钉已确认回复成功", trace)
        else:
            log.warning("[%s] 未确认回复成功，请先核对待办再决定是否重发", trace)
        return ding.AckMessage.STATUS_OK, "OK"


def build_client():
    client = ding.DingTalkStreamClient(ding.Credential(*credentials()))
    client.register_callback_handler(ding.ChatbotMessage.TOPIC, EchoTextHandler())
    return client


def interrupt_bot(signum, frame):
    raise KeyboardInterrupt


def main():
    configure_logging()
    # 避免 SDK 将 Ctrl+C 触发的 asyncio 取消当作网络断线重连。
    signal.signal(signal.SIGINT, interrupt_bot)
    try:
        with single_instance():
            log.info("田周的AI v%s | %s / %s | 私聊发送 帮助", VERSION, LABEL, MODEL)
            client = build_client()
            client.start_forever()
            log.info("机器人已停止")
    except DingError as error:
        raise SystemExit(str(error))
    except KeyboardInterrupt:
        log.info("机器人已停止")


if __name__ == "__main__":
    main()

