import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch, Mock
from uuid import uuid4

import DingWebServer as bot
import chat_memory as memory
import course_model


class ChatTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(bot, "DB", Path(tmp) / "test.db"))
        bot.initialize(bot.DB)
        self.enterContext(patch.object(memory, "sessions", {}))
        self.model = self.enterContext(patch.object(course_model, "course_model")).return_value
        self.model.invoke.return_value = Mock(text="收到", tool_calls=[])

    def send(self, question, **kwargs):
        data = dict(senderStaffId="u", senderCorpId="org", conversationId="c",
                    conversationType="1", msgId=uuid4().hex, text={"content": "AI " + question})
        return bot.handle_text({**data, **kwargs})

    def messages(self):
        return self.model.invoke.call_args.args[0][1:]

    def test_history_and_clear(self):
        self.send("代号青竹")
        self.send("代号是什么")
        self.assertEqual(self.messages(), [("human", "代号青竹"), ("ai", "收到"), ("human", "代号是什么")])
        self.assertIn("2 轮", self.send("查看记忆"))
        self.send("清空记忆")
        self.send("现在呢")
        self.assertEqual(self.messages(), [("human", "现在呢")])
        self.assertEqual(self.model.invoke.call_count, 3)

    def test_restart(self):
        self.send("昨天学了 Redis")
        memory.sessions.clear()
        self.send("昨天学了什么")
        self.assertEqual(self.messages()[0], ("human", "昨天学了 Redis"))
        self.send("清空记忆")
        memory.sessions.clear()
        self.assertIn("0 轮", self.send("查看记忆"))

    def test_isolation(self):
        self.send("私聊内容")
        for field in ("senderCorpId", "senderStaffId", "conversationId"):
            self.send("测试", **{field: "other"})
            self.assertEqual(self.messages(), [("human", "测试")])
        self.assertIn("私聊", self.send("清空记忆", conversationType="2"))
        self.assertIn("1 轮", self.send("查看记忆"))

    def test_window_and_expiry(self):
        for i in range(7):
            self.send(str(i))
        self.assertEqual(self.messages()[0], ("human", "1"))
        self.assertEqual(len(self.messages()), 11)
        with bot.connect(bot.DB) as c:
            c.execute("UPDATE messages SET created_at=created_at-1801")
        with patch.object(memory, "monotonic", return_value=memory.monotonic() + 1801):
            self.assertIn("0 轮", self.send("查看记忆"))

    def test_duplicate_failure_and_size(self):
        self.send("原问题", msgId="a")
        self.send("原问题", msgId="a")
        self.model.invoke.assert_called_once()
        self.model.invoke.side_effect = RuntimeError()
        self.assertIn("失败", self.send("失败问题"))
        self.model.invoke.side_effect = None
        self.send("新问题")
        self.assertEqual(self.messages()[0], ("human", "原问题"))
        self.assertEqual(len(self.messages()), 3)
        self.send("字" * 1200)
        self.send("字" * 900)
        self.assertIn("1 轮", self.send("查看记忆"))

    def test_clear_during_generation(self):
        def generate(messages):
            self.assertIn("还在处理", self.send("插入问题"))
            self.send("清空记忆")
            return Mock(text="旧答案", tool_calls=[])
        self.model.invoke.side_effect = generate
        self.assertIn("已丢弃", self.send("正在生成"))
        self.assertIn("0 轮", self.send("查看记忆"))
