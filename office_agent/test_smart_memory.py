"""临时数据库，模拟模型返回，不连接外部服务。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import DingWebServer as bot
import smart_memory as sm
from intent import classify


class MemoryTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(bot, "DB", Path(directory) / "test.db"))
        bot.initialize(bot.DB)
        self.enterContext(patch.object(sm, "pending", {}))
        self.model = self.enterContext(patch.object(sm, "course_model"))
        self.reply = self.model.return_value.bind.return_value.invoke.return_value
        self.reply.text = '{"姓名":"田周","项目代号":"星河 88"}'
        self.store = bot.Store(bot.DB, ("org", "chat", "u"))

    def send(self, text, **overrides):
        data = dict(senderStaffId="u", senderCorpId="org", chatbotCorpId="org",
                    conversationId="chat", conversationType="1", msgId=uuid4().hex,
                    text={"content": text})
        return bot.handle_text({**data, **overrides})

    def test_batch(self):
        self.store.remember("项目代号", "青竹47")
        sentence = "我叫田周，项目代号是星河88。"
        self.assertIn("青竹47 → 星河88", self.send(sentence))
        self.assertIsNone(self.store.lookup("姓名"))
        self.assertIn("已有", self.send("以后叫我小田"))
        self.assertIn("没有有效", self.send("确认保存", senderStaffId="other"))
        self.assertIn("没有有效", self.send("确认保存", conversationId="other"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.assertIn("2 条", self.send("确认保存", msgId="ok"))
        self.assertIn("已处理", self.send("确认保存", msgId="ok"))
        self.assertIn("没有有效", self.send("确认保存"))
        self.assertEqual(dict(self.store.facts()), {"项目代号": "星河88", "姓名": "田周"})
        self.assertIn("一致", self.send(sentence))

    def test_cancel_and_expire(self):
        self.send("我叫田周，项目代号是星河88")
        self.assertIn("已取消", self.send("取消保存"))
        with patch.object(sm, "monotonic", return_value=10):
            self.send("我叫田周，项目代号是星河88")
        with patch.object(sm, "monotonic", return_value=611):
            self.assertIn("没有有效", self.send("确认保存"))
        self.assertFalse(self.store.facts())

    def test_conflict(self):
        self.send("我叫田周，项目代号是星河88")
        self.send("记住 项目代号 新值")
        self.assertIn("本批未保存", self.send("确认保存"))
        self.assertEqual(self.store.facts(), [("项目代号", "新值")])

    def test_reject(self):
        self.assertIn("敏感", self.send("保存资料 我的密码是测试值"))
        self.assertIn("私聊", self.send("我叫小田", conversationType="2"))
        self.assertIn("身份", self.send("我叫小田", senderCorpId="other"))
        self.model.assert_not_called()
        for invalid in ('[]', 'invalid', '{"姓名":"小李"}', '{"未知":"小田"}', '{"姓名":1}'):
            self.reply.text = invalid
            self.assertIn("未保存", self.send("我叫小田"))
        self.assertFalse(sm.pending)
        self.assertFalse(self.store.facts())

    def test_routing(self):
        for message in ("我叫什么名字", "我的项目代号是什么？", "AI 我叫小田", "我叫小田，帮我写介绍",
                        "我喜欢用什么语言？", "不要记住我的姓名"):
            self.assertIn(classify(message).kind, ("lookup", "chat"))
        self.assertEqual(classify("记住 姓名 小田").kind, "memory")
        self.assertEqual(classify("确认创建").kind, "agent")
        self.assertEqual(classify("取消").kind, "agent")

    def test_code_update(self):
        self.reply.text = "{}"
        self.assertIn("青竹47", self.send("我的项目代号改成青竹47"))
        self.assertIn("1 条", self.send("确认保存"))
        self.assertEqual(self.store.lookup("项目代号"), "青竹47")
