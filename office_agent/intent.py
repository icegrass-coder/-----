"""第十课：识别私聊意图，不访问数据库和网络。"""
import re
from typing import NamedTuple
from task_queue import COMMANDS


class Intent(NamedTuple):
    kind: str
    value: str


QUESTION = re.compile(r"[?？]|怎么|如何|为什么|什么是|能否|是否|教程|举例|不要|不用|别创建|[吗呢][。！]?$")
PLAN = re.compile(
    r"^(?:请)?(?:帮我|给我|为我|麻烦你帮我)(?:安排|规划|计划|(?:创建|添加|新建|建|加|列)(?:一[个条份])?待办)"
    r"|^(?:请)?(?:安排|创建|添加|新建)(?:一[个条份])?待办"
    r"|^(?:我想|我要).*(?:帮我安排|加入待办|添加到待办)"
)


PROFILE = re.compile(
    r"^(?:(?:请)?(?:帮我)?记住|保存资料|我叫|以后(?:请)?(?:叫我|称呼我|用)|我(?:比较)?(?:喜欢|习惯)用"
    r"|(?:我的?)?(?:项目代号|项目名称|姓名|称呼|职业|学习方向)(?:是|改|更新|变))"
)


def is_duration(text):
    return bool(re.fullmatch(r"(?:预计\s*)?[1-9]\d*\s*(?:分钟|小时)[。！]?", text))


def classify(text):
    parts = text.split(maxsplit=1)
    head = parts[0].lower() if parts else ""
    tail = parts[1] if len(parts) == 2 else ""
    if not parts or text in ("?", "？", "帮助"):
        return Intent("help", "")
    if head == "ai":
        return Intent("chat", tail)
    if head in COMMANDS:
        return Intent("queue", text)
    if head == "转待办":
        return Intent("transfer", tail)
    if head == "agent" or text in ("确认创建", "取消") or is_duration(text):
        return Intent("agent", text)
    if text == "我的ID":
        return Intent("id", "")
    if text in ("确认保存", "取消保存"):
        return Intent("confirm_memory" if text == "确认保存" else "cancel_memory", "")
    if head == "保存资料":
        return Intent("profile", tail)
    if text in ("数据库演示", "数据库状态", "查看长期记忆") or head in ("记住", "忘记"):
        return Intent("memory", text)
    if text.rstrip("？?。") in ("你记住了什么", "你记住了哪些信息", "查看我的长期记忆"):
        return Intent("memory", "查看长期记忆")
    match = re.fullmatch(r"(?:请问[，, ]*)?我的(.{1,24}?)(?:是什么|是多少|叫什么)[?？。]?", text)
    if match:
        return Intent("lookup", match[1])
    if text.rstrip("？?。") == "我叫什么名字":
        return Intent("lookup", "姓名")
    if QUESTION.search(text) or (PROFILE.match(text) and re.search(r"什么|谁|哪[个位]|不要记|别记|不想保存|帮我写|帮我生成", text)):
        return Intent("chat", text)
    # 第四课快捷命令必须完整匹配首词，口语请求只拟稿。
    if head == "创建待办":
        return Intent("direct", tail)
    if PLAN.match(text):
        return Intent("draft", text)
    if PROFILE.match(text):
        return Intent("profile", text)
    return Intent("chat", text)
