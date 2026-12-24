"""一个本地 Worker，固定消费者名称以便重启后领取未确认消息。"""
import sqlite3
from contextlib import suppress
from time import sleep

from redis import RedisError, ResponseError

from bot_runtime import configure_logging, log, single_instance
from course_model import LABEL, MODEL, ask
from storage import DB, connect, initialize
from office_flow import run_flow
from task_queue import EVENTS, GROUP, HEART, STREAM, client, dispatch

CONSUMER = "local"


def prepare(redis, path):
    try:
        redis.xgroup_create(STREAM, GROUP, id="0", mkstream=True)
    except ResponseError as exc:
        if not str(exc).startswith("BUSYGROUP"):
            raise
    # 单 Worker 启动或重连时，对照 Stream 补回丢失的投递。
    # 仅未完成的消息留在 Stream，教学环境可以一次读取。
    with connect(path) as db:
        unfinished = db.execute("SELECT task_id FROM tasks WHERE task_id GLOB 'q-*' "
                                "AND status IN ('RUNNING','QUEUED')").fetchall()
    if unfinished:
        queued = {fields.get("id") for _, fields in redis.xrange(STREAM)}
        for (job,) in unfinished:
            if job not in queued:
                redis.xadd(STREAM, {"id": job})


def progress(redis, job, state):
    log.info("%s %s", job, state)
    with suppress(RedisError):
        redis.publish(EVENTS, f"{job} {state}")


class Cancelled(Exception):
    pass


def consume(redis, path, job, generate):
    with connect(path) as db:
        row = db.execute("UPDATE tasks SET status='RUNNING',updated_at=unixepoch() "
                         "WHERE task_id=? AND task_id GLOB 'q-*' "
                         "AND status IN ('OUTBOX','QUEUED','RUNNING') RETURNING input_text", (job,)).fetchone()
        flow = db.execute("SELECT mode,approved FROM workflow_jobs WHERE task_id=?", (job,)).fetchone()
    if not row:
        return
    progress(redis, job, "RUNNING")
    def report(stage):
        with connect(path) as db:
            changed = db.execute("UPDATE workflow_jobs SET stage=? WHERE task_id=? AND EXISTS "
                                 "(SELECT 1 FROM tasks WHERE task_id=? AND status='RUNNING')",
                                 (stage, job, job)).rowcount
        if not changed:
            raise Cancelled()
        with suppress(RedisError):
            redis.set(HEART, "1", ex=210)
        progress(redis, job, stage)

    notes = ""
    try:
        if flow:
            pause = flow[0] == "分步任务" and not flow[1]
            state, result, notes = run_flow(path, job, row[0], pause, report)
        else:
            result = generate(row[0])
            state = "DONE"
    except Cancelled:
        return
    except Exception as exc:
        log.warning("%s 模型调用失败 %s", job, type(exc).__name__)
        state = "FAILED"
        result = "请检查模型和本地服务，修复后从断点继续。" if flow else "文本生成失败，请检查模型服务后重新提交。"
    with connect(path) as db:
        if not db.execute("UPDATE tasks SET status=?,preview=?,updated_at=unixepoch() "
                          "WHERE task_id=? AND status='RUNNING'", (state, result, job)).rowcount:
            return
        if notes:
            db.execute("UPDATE workflow_jobs SET notes=? WHERE task_id=?", (notes, job))
    progress(redis, job, state)


def step(redis, path, generate=ask, block=1500):
    redis.set(HEART, "1", ex=210)
    with connect(path) as db:
        waiting = db.execute("SELECT task_id FROM tasks WHERE task_id GLOB 'q-*' "
                             "AND status='OUTBOX' ORDER BY rowid LIMIT 20").fetchall()
    for (job,) in waiting:
        dispatch(path, job, redis)
    # 先读本消费者未 ACK 的消息，再阻塞等待新消息。
    batches = redis.xreadgroup(GROUP, CONSUMER, {STREAM: "0"}, count=1)
    if not batches or not batches[0][1]:
        batches = redis.xreadgroup(GROUP, CONSUMER, {STREAM: ">"}, count=1, block=block)
    for _, messages in batches:
        for entry, fields in messages:
            consume(redis, path, fields.get("id", ""), generate)
            # 只在结果提交 SQLite 后 ACK。仅有一个消费组，随后删除消息。
            with redis.pipeline() as pipe:
                pipe.xack(STREAM, GROUP, entry).xdel(STREAM, entry).execute()


def main():
    configure_logging()
    initialize(DB)
    with single_instance(DB.with_suffix(".worker.lock")), client() as redis:
        while True:
            try:
                prepare(redis, DB)
                log.info("Worker 已就绪 %s / %s", LABEL, MODEL)
                while True:
                    step(redis, DB)
            except (RedisError, sqlite3.Error) as exc:
                log.warning("队列或数据库暂不可用 %s，5 秒后重试", type(exc).__name__)
                sleep(5)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("Worker 已停止")
