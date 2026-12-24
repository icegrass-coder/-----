"""第七课：一次私聊任务对应一张独立的图，等本人确认后再写入。"""
import re
from threading import Lock
from time import monotonic

from langchain_core.tools import tool
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command, interrupt

from bot_runtime import log
from intent import is_duration
from create_todo import create_for_user
from first_agent import build_agent, draft_todo
from get_access_token import DingError

TTL = 600
EXAMPLE = "Agent 帮我安排学习 Redis 消息队列，预计 65 分钟"
pending = {}
lock = Lock()


class TodoRun:
    def __init__(self, user_id, source_id, store, question):
        self.store = store
        self.question = question
        self.external = None
        self.config = {"configurable": {"thread_id": source_id}, "recursion_limit": 20}
        self.expires = monotonic() + TTL
        self.preview = None
        self.waiting_question = None
        self.approved = False
        self.receipt = None
        self.graph = None
        self.user_id = user_id
        self.source_id = source_id

    def record(self, status):
        self.store.task(self.source_id, self.question, status, self.preview, self.external)

    def start(self, question):
        @tool(return_direct=True)
        def create_dingtalk_todo(title: str, minutes: int) -> str:
            """提交一条待办供本人确认。title 为任务名称，minutes 为预计总分钟数。"""
            title = title.strip()
            if not title or len(title) > 120 or not title.isprintable() or minutes <= 0:
                return "标题或时长无效"
            draft = draft_todo.invoke({"title": title, "minutes": minutes})
            # interrupt 恢复时会从工具开头重跑，写操作只能放在它后面。
            if interrupt(draft) != "approve":
                return "未批准"
            with lock:
                if not self.approved or self.preview != draft:
                    return "未批准"
                self.approved = False
            subject = f"{title}（预计 {minutes} 分钟）"
            try:
                task_id = create_for_user(self.user_id, subject, self.source_id)
                self.external = task_id
                self.receipt = f"待办已创建：{subject}\n待办 ID：{task_id}"
            except DingError as error:
                self.receipt = f"{error} 请先核对钉钉待办，避免重复创建。"
            return "处理结束"

        self.graph = build_agent(create_dingtalk_todo, checkpointer=InMemorySaver())
        result = self.graph.invoke({"messages": [("user", question)]}, self.config)
        pauses = result.get("__interrupt__", ())
        if len(pauses) == 1 and isinstance(pauses[0].value, str):
            return pauses[0].value

    def confirm(self):
        self.approved = True
        self.graph.invoke(Command(resume="approve"), self.config)


def handle_agent(key, text, source_id, trace, store):
    """key 来自钉钉回调，模型不能选择接收人。每个会话只允许一份草稿。"""
    with lock:
        now = monotonic()
        for expired in [k for k, v in pending.items() if v.expires <= now]:
            pending[expired].record("EXPIRED")
            del pending[expired]
        run = pending.get(key)
        if text == "取消":
            if run:
                run.record("CANCELLED")
            pending.pop(key, None)
            return "已取消，未创建待办。" if run else "当前没有待确认的草稿。"
        if text == "确认创建":
            if not run or not run.preview:
                return "没有可确认的草稿。请等待预览或重新发送 Agent 指令。"
            run.record("SUBMITTING")
            del pending[key]
        else:
            parts = text.split(maxsplit=1)
            question = text if is_duration(text) else (parts[1] if len(parts) == 2 else "")
            if run and run.waiting_question:
                if not is_duration(question):
                    return "还在等待上一条任务的时长，请回复 65 分钟 或 取消。"
                question = f"{run.waiting_question}，预计时长为 {question}"
                run.waiting_question = None
            elif run:
                if not run.preview:
                    return "正在生成草稿，请稍候，或回复“取消”。"
                return f"已有草稿，未替换。\n{run.preview}\n请回复“确认创建”或“取消”。"
            else:
                if not question or is_duration(question):
                    return f"请提供任务和数字时长，例如：{EXAMPLE}"
                for name in re.findall(r"\{([^{}]+)\}", question):
                    value = store.lookup(name)
                    if not value:
                        return f"未找到长期记忆「{name}」，请先使用 记住 指令。"
                    question = question.replace("{" + name + "}", value)
                run = pending[key] = TodoRun(key[-1], source_id, store, question)
                if not re.search(r"\d\s*(分钟|小时)", question):
                    run.waiting_question = question
                    run.record("WAITING")
                    return "已记住任务，请在 10 分钟内补充数字时长，例如 65 分钟 或 2 小时。也可回复“取消”。"
            run.question = question
            run.record("GENERATING")

    # 模型推理和 HTTP 请求均在锁外执行。
    started = monotonic()
    if text == "确认创建":
        log.info("[%s] 收到确认，恢复 Agent 调用钉钉", trace)
        try:
            run.confirm()
        except Exception as error:
            log.warning("[%s] Agent 恢复异常 %s", trace, type(error).__name__)
        run.record("COMPLETED" if run.external else "UNKNOWN")
        log.info("[%s] Agent 提交流程结束，耗时 %.2f 秒", trace, monotonic() - started)
        return run.receipt or "未能确认创建结果，请先查看钉钉待办，勿重复提交。"

    log.info("[%s] Agent 开始生成草稿", trace)
    try:
        preview = run.start(question)
    except Exception as error:
        log.warning("[%s] Agent 生成异常 %s", trace, type(error).__name__)
        preview = None
    with lock:
        if pending.get(key) is not run:
            return "原请求已取消或过期。"
        if not preview:
            run.record("FAILED")
            del pending[key]
            return f"未生成单条有效草稿，没有创建待办。请检查模型或重试，例如：{EXAMPLE}"
        run.preview = preview
        run.record("DRAFT")
        run.expires = monotonic() + TTL
    log.info("[%s] Agent 已暂停等待确认，耗时 %.2f 秒", trace, monotonic() - started)
    return f"{preview}\n尚未写入钉钉。请在 10 分钟内回复“确认创建”或“取消”。"
