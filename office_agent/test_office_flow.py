"""临时业务库、真实 LangGraph SQLite 断点与模拟模型。"""
import asyncio
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch
from uuid import uuid4

import DingWebServer as bot
import office_flow as flow
import queue_worker as worker
import task_queue as queue
from storage import Store, connect, initialize


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "trial.db"
        self.enterContext(patch.object(bot, "DB", self.path))
        self.enterContext(patch.object(queue, "client"))
        initialize(self.path)
        self.store = Store(self.path, ("org", "room", "u"))
        self.calls = []
        self.enterContext(patch.object(worker, "run_flow", lambda *a: flow.run_flow(*a, call=self.fake)))

    def fake(self, role, data):
        self.calls.append(role)
        if role == "draft":
            self.assertEqual(data["analysis"], "analysis")
            self.assertEqual(data["risks"], "risks")
        return "通过" if role == "review" else role

    def send(self, text, **kwargs):
        data = dict(senderStaffId="u", senderCorpId="org", chatbotCorpId="org",
                    conversationId="room", conversationType="1", msgId=uuid4().hex, text={"content": text})
        return bot.handle_text({**data, **kwargs})

    def submit(self, text):
        self.assertIn("已提交", self.send(text))
        with connect(self.path) as db:
            return db.execute("SELECT task_id FROM tasks ORDER BY rowid DESC LIMIT 1").fetchone()[0]

    def consume(self, job):
        worker.consume(Mock(), self.path, job, None)

    def test_pause_resume(self):
        self.assertIn("未找到", self.send("分步任务 为{项目代号}写计划"))
        self.store.remember("项目代号", "青竹47")
        job = self.submit("分步任务 为{项目代号}写计划")
        self.assertIn("青竹47", self.send("我的任务"))
        self.consume(job)
        self.assertEqual(self.calls, ["plan"])
        self.assertIn("等待继续", self.send("任务状态"))
        self.assertIn("没有匹配", self.send("继续任务 " + job, senderStaffId="other"))
        self.assertIn("没有匹配", self.send("任务过程 " + job, conversationId="other"))
        self.assertIn("已提交", self.send("继续任务 " + job))
        self.consume(job)
        self.consume(job)
        self.assertCountEqual(self.calls, ["plan", "analysis", "risks", "draft", "review"])
        self.assertIn("draft", self.send("任务结果"))
        self.assertIn("审校员", self.send("任务过程"))
        with patch.object(bot, "handle_agent", return_value="草稿") as handler:
            self.assertIn("请提供", self.send(f"转待办 {job} 45分钟", senderStaffId="other"))
            self.assertIn("草稿", self.send(f"转待办 {job} 45分钟"))
            handler.assert_called_once()
            self.assertIn("draft", handler.call_args.args[1])

    def test_cancel(self):
        job = self.submit("办公任务 写一份会议提纲")
        self.assertIn("没有匹配", self.send("取消任务 " + job, conversationId="other"))
        self.assertIn("已取消", self.send("取消任务 " + job))
        self.consume(job)
        self.assertFalse(self.calls)
        self.assertIn("无法操作", self.send("继续任务 " + job))

    def test_failed_resume(self):
        job = self.submit("办公任务 写周报")
        def fail(role, data):
            if role == "draft":
                raise RuntimeError("fake")
            return self.fake(role, data)
        with patch.object(worker, "run_flow", lambda *a: flow.run_flow(*a, call=fail)):
            self.consume(job)
        self.assertIn("执行失败", self.send("任务状态"))
        self.assertIn("已提交", self.send("继续任务 " + job))
        self.consume(job)
        self.assertEqual(self.calls.count("plan"), 1)
        self.assertEqual(self.calls.count("risks"), 1)
        self.assertIn("已完成", self.send("任务结果"))

    def test_process_exit(self):
        # 直接结束子进程，不执行 finally，验证已经落盘的步骤可供新进程读取。
        code = """
import os,sys
from pathlib import Path
from office_flow import run_flow
def call(role, data):
    if role == 'draft':
        os._exit(23)
    return role
run_flow(Path(sys.argv[1]),'trial','write',False,print,call)
"""
        result = subprocess.run([sys.executable, "-c", code, str(self.path)],
                                cwd=Path(__file__).parent, capture_output=True, timeout=45)
        self.assertEqual(result.returncode, 23, result.stderr)
        def revise(role, data):
            self.calls.append(role)
            return role
        state, text, notes = flow.run_flow(self.path, "trial", "write", False, Mock(), revise)
        self.assertEqual(self.calls, ["draft", "review", "revision"])
        self.assertEqual((state, text), ("DONE", "revision"))
        self.assertIn("analysis", notes)

    def test_alert(self):
        job = self.submit("通知任务 写周报")
        self.consume(job)
        handler = Mock()
        handler.reply_text.return_value = {"errcode": 0}
        with patch.object(asyncio, "sleep", new_callable=AsyncMock):
            for user in ("other", "u"):
                asyncio.run(bot.notify_once(handler, "session", job, (user, "org", "room")))
        handler.reply_text.assert_called_once()
        self.assertIn(job, handler.reply_text.call_args.args[0])
