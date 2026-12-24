"""第十二课：SQLite 保留任务，Redis Stream 传递编号，Pub/Sub 广播进度。"""
import re
from uuid import NAMESPACE_URL, uuid5

from redis import Redis, RedisError
from redis.backoff import NoBackoff
from redis.retry import Retry

from storage import connect

STREAM = "office:jobs"
GROUP = "writers"
EVENTS = "office:progress"
HEART = "office:worker"
LABELS = {"OUTBOX": "等待投递", "QUEUED": "已排队", "RUNNING": "执行中",
          "DONE": "已完成", "FAILED": "执行失败", "PAUSED": "等待继续", "CANCELLED": "已取消"}
MODES = ("办公任务", "分步任务", "通知任务")
COMMANDS = (*MODES, "后台任务", "任务状态", "任务结果", "任务过程", "我的任务", "队列状态", "继续任务", "取消任务")


def client():
    return Redis(host="127.0.0.1", port=16379, decode_responses=True,
                 socket_connect_timeout=1, socket_timeout=3, retry=Retry(NoBackoff(), 0))


def dispatch(path, job, redis):
    # 先投递再标记。若中途退出，重复投递由单消费者和终态检查兜底。
    redis.xadd(STREAM, {"id": job})
    with connect(path) as db:
        db.execute("UPDATE tasks SET status='QUEUED',updated_at=unixepoch() "
                   "WHERE task_id=? AND status='OUTBOX'", (job,))


def enqueue(store, job):
    try:
        with client() as redis:
            dispatch(store.path, job, redis)
        note = "已提交后台队列"
    except RedisError:
        note = "已保存到本地，队列投递暂未确认，Worker 连接恢复后自动检查。请勿重发"
    return f"{note}。编号 {job}\n稍后发送 任务结果 {job} 查看。"


def submit(store, prompt, msg_id, mode="后台任务"):
    if not msg_id:
        return "缺少消息编号，未提交。"
    if not prompt or len(prompt) > 1800:
        return "请提供 1 到 1800 字的任务，例如：后台任务 写一份 Redis 学习计划"
    if mode in MODES:
        values = {}
        for name in set(re.findall(r"\{([^{}]{1,24})\}", prompt)):
            value = store.lookup(name)
            if value is None:
                return f"未找到本人记忆「{name}」，未提交。"
            values[name] = value
        prompt = re.sub(r"\{([^{}]{1,24})\}", lambda m: values[m[1]], prompt)
        if len(prompt) > 1800:
            return "替换记忆后超过 1800 字，请精简任务。"
    job = "q-" + uuid5(NAMESPACE_URL, f"office/{store.cid}/{msg_id}").hex[:16]
    with connect(store.path) as db:
        inserted = db.execute("INSERT OR IGNORE INTO tasks(task_id,conversation_pk,input_text,status) "
                              "VALUES(?,?,?,'OUTBOX')", (job, store.cid, prompt)).rowcount
        if inserted and mode in MODES:
            db.execute("INSERT INTO workflow_jobs(task_id, mode) VALUES (?,?)", (job, mode))
    if not inserted:
        return f"已接收过该消息，未重复提交。发送 任务状态 {job}"
    reply = enqueue(store, job)
    if mode == "分步任务":
        reply += "\n计划完成后会暂停。发送 任务状态 查看计划和继续指令。"
    if mode == "通知任务":
        reply += "\n15 分钟内尝试在此私聊提醒，超时或重启后请自行查询。"
    return reply


def control(store, command, job, msg_id):
    if not msg_id or not re.fullmatch("q-[a-f0-9]{16}", job):
        return f"请提供完整任务编号，例如 {command} q-0123456789abcdef"
    with connect(store.path) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT status FROM tasks JOIN workflow_jobs USING(task_id) "
                         "WHERE conversation_pk=? AND task_id=?", (store.cid, job)).fetchone()
        if not row:
            return "当前会话没有匹配的办公任务。"
        cancel = command == "取消任务"
        allowed = ("PAUSED", "FAILED", "QUEUED", "OUTBOX", "RUNNING") if cancel else ("PAUSED", "FAILED")
        if row[0] not in allowed:
            return f"当前状态为{LABELS[row[0]]}，无法操作。"
        source = uuid5(NAMESPACE_URL, f"control/{store.cid}/{msg_id}").hex
        if not db.execute("INSERT OR IGNORE INTO processed_messages(source_id,conversation_pk) VALUES (?,?)",
                          (source, store.cid)).rowcount:
            return "消息已处理。"
        db.execute("UPDATE tasks SET status=?, preview=NULL,updated_at=unixepoch() WHERE task_id=?",
                   ("CANCELLED" if cancel else "OUTBOX", job))
        if cancel:
            return f"{job} 已取消。正在进行的模型调用可能稍后才停止。"
        db.execute("UPDATE workflow_jobs SET approved=CASE WHEN ?='PAUSED' THEN 1 ELSE approved END, "
                   "stage='等待恢复' WHERE task_id=?", (row[0], job))
    return enqueue(store, job)


def queue_command(store, text, msg_id):
    command, *args = text.split(maxsplit=1)
    arg = args[0] if args else ""
    if command in (*MODES, "后台任务"):
        return submit(store, arg, msg_id, command)
    if command in ("继续任务", "取消任务"):
        return control(store, command, arg, msg_id)
    if command == "队列状态":
        try:
            with client() as redis:
                recent = redis.exists(HEART)
            return "Redis 已连接，" + ("近期有 Worker 心跳。" if recent else "未检测到近期 Worker 心跳。")
        except RedisError:
            return "Redis 暂不可用，本地任务仍可查询。"
    sql = ("SELECT task_id,status,input_text,preview FROM tasks "
           "WHERE conversation_pk=? AND task_id GLOB 'q-*'")
    with connect(store.path) as db:
        rows = db.execute(sql + " AND (?='' OR task_id=?) ORDER BY rowid DESC LIMIT 5",
                          (store.cid, arg, arg)).fetchall()
        flow = rows and db.execute("SELECT stage,notes FROM workflow_jobs WHERE task_id=?", (rows[0][0],)).fetchone()
    if not rows:
        return "当前会话没有匹配的后台任务。"
    if command == "我的任务":
        return "\n".join(f"{job} {LABELS[state]} {prompt[:32]}" for job, state, prompt, _ in rows)
    job, state, _, result = rows[0]
    answer = f"{job} · {LABELS[state]}"
    if flow and state == "RUNNING":
        answer += " · " + flow[0]
    if flow and state == "PAUSED":
        return f"{answer}\n计划：{result}\n继续任务 {job}\n或 取消任务 {job}"
    if flow and state == "FAILED":
        return f"{answer} · {flow[0]}\n{result}\n继续任务 {job}"
    if command == "任务过程" and flow:
        return answer + "\n" + (flow[1] or "暂无分工记录")
    if state == "FAILED" or (state == "DONE" and command == "任务结果"):
        answer += "\n" + result
    return answer


def todo_request(store, text):
    """只读本私聊的成稿。生成计划需明确时长，真实写入仍要本人确认。"""
    match = re.fullmatch(r"(q-[0-9a-f]{16})\s+([1-9]\d{0,3})\s*分钟", text)
    if not match:
        return None
    with connect(store.path) as db:
        row = db.execute("SELECT preview FROM tasks JOIN workflow_jobs USING(task_id) "
                         "WHERE task_id=? AND conversation_pk=? AND status='DONE'",
                         (match[1], store.cid)).fetchone()
    if not row:
        return None
    # 不把成稿中的花括号再次转换成记忆引用。
    title = re.sub(r"[{}#*`]", "", row[0]).strip().split("\n")[0][:48]
    return f"Agent 跟进文稿《{title}》，预计 {match[2]} 分钟"
