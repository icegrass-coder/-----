"""办公助手入口：私聊问答、记忆、待办与可恢复的后台工作流。"""
import asyncio
import re
import signal
import sqlite3
from uuid import NAMESPACE_URL, uuid4, uuid5

import dingtalk_stream as ding

from bot_runtime import configure_logging, log, single_instance
from chat_memory import chat
from course_model import LABEL, MODEL, ModelError, ask
from create_todo import create_for_user
from ding_agent import handle_agent
from intent import classify
from smart_memory import manage
from task_queue import queue_command, todo_request
from get_access_token import DingError, credentials

from storage import DB, Store, initialize, connect
VERSION = "1.0.0"


def memory_command(store, text):
    if text == "数据库状态":
        return store.summary()
    if text == "数据库演示":
        name = "练习_" + uuid4().hex
        lines = ["SQLite 实操 · 临时记录"]
        try:
            for verb, value in [("INSERT 新增", "青竹47"), ("UPDATE 修改", "星河88")]:
                store.remember(name, value)
                lines.append(f"{verb} → SELECT 查询得到 {store.lookup(name)}")
        finally:
            store.forget(name)
        lines.append(f"DELETE 删除 → SELECT 查询得到 {store.lookup(name) or '空'}")
        return "\n".join(lines)
    if text == "查看长期记忆":
        rows = store.facts(10)
        return "最近的长期记忆（最多 10 条）\n" + ("\n".join(f"{k} = {v}" for k,v in rows) or "暂无")
    parts = text.split(maxsplit=2)
    if parts[0] == "忘记":
        if len(parts) != 2:
            return "示例：忘记 项目代号"
        return "已删除这条长期记忆。历史对话可用 AI 清空记忆 删除。" if store.forget(parts[1]) else "未找到这条记忆。"
    if len(parts) != 3 or len(parts[1]) > 24 or len(parts[2]) > 120 or not parts[2].isprintable():
        return "示例：记住 项目代号 青竹47。名称最多 24 字，内容限单行 120 字。"
    store.remember(parts[1], parts[2])
    return f"已保存长期记忆：{parts[1]} = {parts[2]}"


def handle_text(data, trace="-"):
    text = data["text"]["content"].strip()
    intent = classify(text)
    if intent.kind == "help":
        return (f"v{VERSION} 直接提问，如：我的项目代号是什么？也可发 我的ID。模型为 {LABEL} / {MODEL}。\n"
                "说“以后叫我小田”或“保存资料 我喜欢用Python开发”，核对预览后回复 确认保存 或 取消保存。\n"
                "数据库演示、数据库状态、记住 项目代号 青竹47（直接保存）、查看长期记忆、忘记 项目代号。\n"
                "普通问答会向模型发送近期问答和最近的长期记忆，请勿输入密钥。\n"
                "AI 问题 可指定只问答。AI 查看记忆、AI 清空记忆。\n"
                "帮我安排学习 Redis 或 Agent 学习 Redis → 再发 65 分钟 → 预览后回复 确认创建 或 取消。\n"
                "后台任务 写一份学习计划 → 我的任务、任务状态、任务结果（可加编号）、队列状态。仅生成文本。\n"
                "办公任务 为{项目名称}写周报 → 多个助手协作拟稿。分步任务 在计划后暂停，通知任务 尝试私聊提醒。\n"
                "转待办 编号 60分钟 → 生成跟进草稿，核对后再发 确认创建。\n"
                "任务过程、继续任务 编号、取消任务 编号。以上任务只生成文稿。\n"
                "创建待办 标题 → 直接生成真实待办。")

    # 只在组织内单聊中操作，身份来自回调，不能用聊天文字指定其他用户。
    if str(data.get("conversationType")) != "1":
        return "请单独私聊机器人使用该指令。"
    user_id = data.get("senderStaffId")
    if not user_id or (data.get("chatbotCorpId") and data["chatbotCorpId"] != data.get("senderCorpId")):
        return "未识别到本组织的用户身份，请使用内部账号。"
    key = (data.get("senderCorpId"), data.get("conversationId"), user_id)
    store = Store(DB, key, data.get("senderNick"))
    log.info("[%s] 私聊意图 %s", trace, intent.kind)
    if intent.kind == "queue":
        return queue_command(store, intent.value, data.get("msgId"))
    if intent.kind == "transfer":
        text = todo_request(store, intent.value)
        if not text:
            return "请提供本私聊中已完成的办公任务编号和时长，例如：转待办 q-0123456789abcdef 60分钟"
    if intent.kind in ("profile", "confirm_memory", "cancel_memory"):
        if not data.get("msgId") or not key[1]:
            return "缺少消息或会话编号，未修改记忆。"
        source = uuid5(NAMESPACE_URL, f"{user_id}/{data['msgId']}").hex
        if not store.claim(source):
            return "消息已处理。"
        return manage(store, intent.kind, intent.value, trace)
    if intent.kind == "memory":
        text = intent.value
        if text.split()[0] in ("记住","忘记","数据库演示"):
            if not data.get("msgId"):
                return "缺少消息编号，未修改记忆。"
            if not store.claim(uuid5(NAMESPACE_URL, f"{user_id}/{data['msgId']}").hex):
                return "消息已处理。"
        return memory_command(store, text)
    if intent.kind == "lookup":
        value = store.lookup(intent.value)
        if value is not None:
            return f"长期记忆 · {intent.value} = {value}"
    if intent.kind in ("chat", "lookup"):
        if text == "清空记忆":
            return "如需清空当前会话的短期记忆，请发送 AI 清空记忆。"
        question = text if intent.kind == "lookup" else intent.value
        if not question:
            return "示例：AI 用一句话解释消息队列"
        try:
            answer = chat(key, question, data.get("msgId"), ask, trace, store)
            return f"{LABEL} / {MODEL}（仅回答）\n" + answer
        except ModelError as error:
            return str(error)
    if intent.kind == "id":
        return f"UserId：{user_id}"

    if intent.kind == "direct" and not intent.value:
        return "请在指令和标题之间留空格，例如：创建待办 学习钉钉接口"
    if not data.get("msgId"):
        return "消息缺少 msgId，未创建待办。"
    source_id = uuid5(NAMESPACE_URL, f"{user_id}/{data['msgId']}").hex
    if not store.claim(source_id):
        return "本条消息已接收，不重复提交。请查看钉钉待办。"
    if intent.kind != "direct":
        command = "Agent " + text if intent.kind == "draft" else text
        return handle_agent(key, command, source_id, trace, store)
    title = intent.value
    store.task(source_id, title, "SUBMITTING")
    try:
        external = create_for_user(user_id, title, source_id)
    except DingError as error:
        store.task(source_id, title, "UNKNOWN")
        return f"{error} 请先查看钉钉待办，确认未创建后再发新消息。"
    store.task(source_id, title, "COMPLETED", external=external)
    return f"待办已创建：{title}"


def notice_status(job, user, corp, room):
    with connect(DB) as db:
        return db.execute("""SELECT t.status FROM tasks t JOIN workflow_jobs w USING(task_id)
            JOIN conversations c ON c.id=t.conversation_pk JOIN users u ON u.id=c.user_pk
            WHERE t.task_id=? AND w.mode='通知任务' AND u.user_id=? AND u.corp_id=?
            AND c.conversation_id=?""", (job, user, corp, room)).fetchone()


async def notify_once(handler, message, job, identity):
    # 会话回调仅保留在当前进程，不在数据库内存放 webhook 或票据。
    try:
        for _ in range(300):
            await asyncio.sleep(3)
            row = await asyncio.to_thread(notice_status, job, *identity)
            if not row or row[0] == "CANCELLED":
                return
            if row[0] in ("DONE", "FAILED"):
                state = "已完成" if row[0] == "DONE" else "执行失败"
                result = await asyncio.to_thread(handler.reply_text, f"办公任务{state}，请发送 任务结果 {job}", message)
                if not result or result.get("errcode") != 0:
                    log.warning("%s 任务提醒未确认送达", job)
                return
    except Exception as exc:
        log.warning("%s 任务提醒异常 %s", job, type(exc).__name__)


watchers = set()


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
            answer = "本地数据库异常。若刚才提交了待办，请先在钉钉核对结果，避免重复创建。"
        result = await asyncio.to_thread(self.reply_text, answer, message)
        if result and result.get("errcode") == 0:
            log.info("[%s] 钉钉已确认回复成功", trace)
            data = callback.data
            match = re.search(r"。编号 (q-[a-f0-9]{16})\n", answer)
            if match and data["text"]["content"].strip().split(maxsplit=1)[:1] == ["通知任务"]:
                identity = (data["senderStaffId"], data.get("senderCorpId") or "", data.get("conversationId") or "")
                watcher = asyncio.create_task(notify_once(self, message, match[1], identity))
                watchers.add(watcher)
                watcher.add_done_callback(watchers.discard)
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
            initialize(DB)
            with connect(DB) as c:
                c.execute("UPDATE tasks SET status='INTERRUPTED' WHERE status IN ('WAITING','DRAFT','GENERATING')")
                c.execute("UPDATE tasks SET status='UNKNOWN' WHERE status='SUBMITTING'")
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

