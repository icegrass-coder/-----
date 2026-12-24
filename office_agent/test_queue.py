"""临时 SQLite 与随机 Redis 键。独立运行集成测试时设置 QUEUE_TEST=1。"""
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import DingWebServer as bot
import queue_worker as worker
import task_queue as queue
from storage import Store, connect, initialize


class QueueTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "trial.db"
        self.enterContext(patch.object(bot, "DB", self.path))
        initialize(self.path)
        self.store = Store(self.path, ("org", "room", "u"))
        self.data = dict(senderStaffId="u", senderCorpId="org", chatbotCorpId="org",
                         conversationId="room", conversationType="1", msgId="msg")

    def send(self, text, **overrides):
        return bot.handle_text({**self.data, **overrides, "text": {"content": text}})

    def job(self):
        with connect(self.path) as db:
            return db.execute("SELECT task_id FROM tasks").fetchone()[0]

    def test_offline(self):
        with patch.object(queue, "client", side_effect=queue.RedisError):
            self.assertIn("已保存到本地", self.send("后台任务 写日报"))
            self.assertIn("未重复", self.send("后台任务 写日报"))
            self.assertIn("等待投递", self.send("任务状态"))
            self.assertIn("没有匹配", self.send("任务结果 " + self.job(), senderStaffId="other"))
            self.assertIn("没有匹配", self.send("我的任务", conversationId="other"))
            self.assertIn("暂不可用", self.send("队列状态"))

    def test_reject(self):
        with patch.object(queue, "client") as client:
            self.assertIn("私聊", self.send("后台任务 写日报", conversationType="2"))
            self.assertIn("身份", self.send("后台任务 写日报", senderCorpId="outside"))
            self.assertIn("缺少", self.send("后台任务 写日报", msgId=None))
            self.assertIn("1800", self.send("后台任务"))
            client.assert_not_called()

    def test_failure(self):
        with patch.object(queue, "client"):
            self.send("后台任务 写日报")
        generate = Mock(side_effect=RuntimeError("secret"))
        for _ in range(2):
            worker.consume(Mock(), self.path, self.job(), generate)
        generate.assert_called_once()
        self.assertIn("执行失败", self.send("任务结果"))
        self.assertNotIn("secret", self.send("任务结果"))

    @unittest.skipUnless(os.getenv("QUEUE_TEST") == "1", "需要本机 Redis")
    def test_stream(self):
        redis = self.enterContext(queue.client())
        prefix = "test:" + uuid4().hex
        for name in ("STREAM", "HEART", "EVENTS"):
            for module in (worker, queue):
                self.enterContext(patch.object(module, name, prefix + name))
        self.addCleanup(redis.delete, worker.STREAM, worker.HEART)
        worker.prepare(redis, self.path)
        events = self.enterContext(redis.pubsub())
        events.subscribe(worker.EVENTS)
        self.assertEqual(events.get_message(timeout=2)["type"], "subscribe")
        self.assertIn("已提交", self.send("后台任务 写日报"))
        job = self.job()
        self.assertEqual(redis.xrange(queue.STREAM)[0][1], {"id": job})
        # 消费后退出，未确认的消息应由同名 Worker 接手。
        redis.xreadgroup(worker.GROUP, worker.CONSUMER, {worker.STREAM: ">"})
        self.assertEqual(redis.xpending(worker.STREAM, worker.GROUP)["pending"], 1)
        generate = Mock(return_value="日报正文")
        worker.step(redis, self.path, generate, block=100)
        self.assertIn("日报正文", self.send("任务结果 " + job))
        for state in ("RUNNING", "DONE"):
            self.assertEqual(events.get_message(timeout=2)["data"], job + " " + state)
        redis.xadd(queue.STREAM, {"id": job})
        worker.step(redis, self.path, generate, block=100)
        generate.assert_called_once_with("写日报")
        self.assertEqual(redis.xpending(worker.STREAM, worker.GROUP)["pending"], 0)
        self.assertEqual(redis.xlen(worker.STREAM), 0)
        self.send("后台任务 恢复任务", msgId="lost")
        redis.delete(worker.STREAM)
        worker.prepare(redis, self.path)
        worker.step(redis, self.path, generate, block=100)
        generate.assert_called_with("恢复任务")
        with patch.object(queue, "client", side_effect=queue.RedisError):
            self.send("后台任务 写周报", msgId="offline")
        worker.step(redis, self.path, generate, block=100)
        generate.assert_called_with("写周报")
        self.assertIn("已完成", self.send("任务状态"))
        self.assertIn("近期有", self.send("队列状态"))
