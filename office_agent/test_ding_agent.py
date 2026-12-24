"""跑真实的 Deep Agent 图，只替换模型和外部 HTTP。"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from langchain_core.messages import AIMessage

import DingWebServer as bot
import ding_agent
from test_first_agent import DemoModel
from test_lessons import response


class DingAgentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(bot, "DB", Path(tmp.name) / "test.db"))
        bot.initialize(bot.DB)
        self.enterContext(patch.object(ding_agent, "pending", {}))
        self.enterContext(patch("get_access_token.credentials", return_value=("k", "s")))
        self.post = self.enterContext(patch("get_access_token.requests.post"))
        self.post.side_effect = [
            response({"accessToken": "t", "expireIn": 7200}),
            response({"errcode": 0, "result": {"unionid": "union"}}),
            response({"id": "task007"}),
        ]
        self.model = self.enterContext(patch("first_agent.course_model"))
        self.model.return_value = DemoModel(messages=iter([
            AIMessage(content="", tool_calls=[{
                "name": "create_dingtalk_todo", "args": {"title": "学习 Redis", "minutes": 65},
                "id": "tool1",
            }]),
        ]))

    def send(self, text, **kwargs):
        data = dict(senderStaffId="u", senderCorpId="org", chatbotCorpId="org",
                    conversationId="chat", conversationType="1", msgId=uuid4().hex,
                    text={"content": text})
        return bot.handle_text({**data, **kwargs})

    def test_natural_memory(self):
        with patch.object(bot, "ask", return_value="参考资料") as ask:
            self.send("记住 项目代号 星河88")
            self.assertIn("星河88", self.send("我的项目代号是什么？"))
            ask.assert_not_called()
            self.assertIn("参考资料", self.send("请帮我写项目介绍"))
            self.assertIn("星河88", str(ask.call_args.kwargs["history"]))
            self.send("再短一点")
            self.assertIn(("human", "请帮我写项目介绍"), ask.call_args.kwargs["history"])
            self.assertNotIn("星河88", self.send("我的项目代号是什么", senderStaffId="other"))
            self.assertNotIn("星河88", str(ask.call_args))
        self.post.assert_not_called()

    def test_natural_chat(self):
        with patch.object(bot, "ask", return_value="解答") as ask:
            for text in ("111", "怎么创建待办？", "创建待办 怎么用", "不要帮我创建待办", "确认创建？"):
                self.assertIn("解答", self.send(text))
                self.assertEqual(ask.call_args.args[0], text)
            self.assertIn("私聊", self.send("你好", conversationType="2"))
            self.assertIn("身份", self.send("你好", senderCorpId="outside"))
            self.assertIn("请发送", self.send("清空记忆"))
            self.assertEqual(ask.call_count, 5)
        self.assertFalse(ding_agent.pending)
        self.post.assert_not_called()

    def test_natural_draft(self):
        self.assertIn("补充", self.send("帮我安排学习 Redis"))
        self.assertIn("尚未写入", self.send("65 分钟"))
        self.post.assert_not_called()
        self.assertIn("已取消", self.send("取消"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.post.assert_not_called()

    def test_natural_confirm(self):
        self.assertIn("尚未写入", self.send("帮我创建一个待办，学习 Redis 65 分钟"))
        self.post.assert_not_called()
        self.assertIn("task007", self.send("确认创建"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.assertEqual(self.post.call_count, 3)

    def test_confirm_once(self):
        self.assertIn("分 3 段", self.send(ding_agent.EXAMPLE, msgId="draft"))
        self.assertIn("不重复", self.send(ding_agent.EXAMPLE, msgId="draft"))
        self.assertIn("未替换", self.send("Agent 看书 30 分钟"))
        self.assertIn("没有可确认", self.send("确认创建", senderStaffId="other"))
        self.assertIn("没有可确认", self.send("确认创建", conversationId="other"))
        self.post.assert_not_called()
        self.assertIn("task007", self.send("确认创建", msgId="yes"))
        self.assertIn("不重复", self.send("确认创建", msgId="yes"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual(self.post.call_args_list[1].kwargs["json"]["userid"], "u")
        body = self.post.call_args.kwargs["json"]
        self.assertEqual(body["executorIds"], ["union"])
        self.assertEqual(body["subject"], "学习 Redis（预计 65 分钟）")
        with bot.connect(bot.DB) as c:
            self.assertEqual(c.execute("SELECT status,external_task_id FROM tasks").fetchall(),
                             [("COMPLETED", "task007")])

    def test_database_demo(self):
        self.send("记住 项目代号 青竹47")
        self.assertIn("空", self.send("数据库演示"))
        self.assertIn("青竹47", self.send("查看长期记忆"))
        self.assertNotIn("青竹47", self.send("查看长期记忆", senderStaffId="other"))
        self.send("记住 项目代号 星河88")
        self.assertIn("星河88", self.send("查看长期记忆"))
        self.send("忘记 项目代号")
        self.assertIn("暂无", self.send("查看长期记忆"))
        self.assertIn("未找到", self.send("Agent 整理{项目代号}，预计 45 分钟"))
        self.post.assert_not_called()

    def test_cancel(self):
        self.send(ding_agent.EXAMPLE)
        self.assertIn("已取消", self.send("取消"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.post.assert_not_called()

    def test_follow_up(self):
        self.assertIn("补充", self.send("Agent 学习 Redis"))
        self.assertIn("请提供任务", self.send("65 分钟", senderStaffId="other"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.assertIn("分 3 段", self.send("65 分钟"))
        self.post.assert_not_called()
        self.assertIn("task007", self.send("确认创建"))

    def test_cancel_before_duration(self):
        self.send("Agent 学习 Redis")
        self.assertIn("已取消", self.send("取消"))
        self.assertIn("请提供任务", self.send("65 分钟"))
        self.model.assert_not_called()

    def test_expiry(self):
        self.send(ding_agent.EXAMPLE)
        with patch("ding_agent.monotonic", return_value=ding_agent.monotonic() + 601):
            self.assertIn("没有可确认", self.send("确认创建"))
        self.post.assert_not_called()

    def test_no_tool_request(self):
        self.model.return_value = DemoModel(messages=iter([AIMessage(content="已经创建")]))
        self.assertIn("没有创建", self.send(ding_agent.EXAMPLE))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.post.assert_not_called()

    def test_invalid(self):
        self.assertIn("私聊", self.send(ding_agent.EXAMPLE, conversationType="2"))
        self.assertIn("身份", self.send(ding_agent.EXAMPLE, senderCorpId="other"))
        self.assertIn("数字时长", self.send("Agent 写报告"))
        self.model.assert_not_called()
        self.post.assert_not_called()

    def test_error_does_not_retry(self):
        self.send(ding_agent.EXAMPLE)
        self.post.side_effect = ding_agent.DingError("超时")
        self.assertIn("超时", self.send("确认创建"))
        self.assertIn("没有可确认", self.send("确认创建"))
        self.post.assert_called_once()
