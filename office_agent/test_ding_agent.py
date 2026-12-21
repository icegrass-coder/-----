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
