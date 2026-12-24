import asyncio
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch, Mock

import DingWebServer as bot
from get_access_token import DingError, get_access_token
from get_user_info import get_union_id


def response(data, status=200):
    return Mock(status_code=status, json=Mock(return_value=data))


@patch("get_access_token.credentials", return_value=("key", "secret"))
@patch("get_access_token.requests.post")
class Lessons(unittest.TestCase):
    def setUp(self):
        self.msg = dict(msgtype="text", text={"content": "创建待办 写报告"},
                        senderStaffId="u", conversationType="1", msgId="m")
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        db = patch.object(bot, "DB", Path(directory.name) / "seen.db")
        db.start()
        bot.initialize(bot.DB)
        self.addCleanup(db.stop)

    def test_flow(self, post, _):
        post.side_effect = [response({"accessToken":"t", "expireIn":7200}),
                            response({"errcode":0, "result":{"unionid":"uid"}}),
                            response({"id":"task"})]
        handler = bot.EchoTextHandler()
        handler.reply_text = Mock(return_value={"errcode":0})
        result = asyncio.run(handler.process(SimpleNamespace(data=self.msg)))
        self.assertEqual(result, (bot.ding.AckMessage.STATUS_OK, "OK"))
        self.assertIn("已创建", handler.reply_text.call_args.args[0])
        self.assertIn("不重复", bot.handle_text(self.msg))
        auth, user, todo = post.call_args_list
        self.assertEqual(auth.kwargs["json"], {"appKey":"key","appSecret":"secret"})
        self.assertEqual(user.kwargs["params"], {"access_token":"t"})
        self.assertEqual(user.kwargs["json"], {"userid":"u"})
        self.assertTrue(todo.args[0].endswith("/uid/tasks"))
        self.assertEqual(todo.kwargs["headers"]["x-acs-dingtalk-access-token"], "t")
        self.assertEqual(todo.kwargs["json"]["executorIds"], ["uid"])
        self.assertEqual(todo.kwargs["json"]["subject"], "写报告")
        links = todo.kwargs["json"]["detailUrl"]
        self.assertEqual(links["appUrl"], links["pcUrl"])
        self.assertTrue(links["pcUrl"].startswith("https://open.dingtalk.com/"))

    def test_local(self, post, _):
        for text, expected in [("我的ID","UserId：u"),("？","直接提问"),("创建待办","空格")]:
            self.assertIn(expected, bot.handle_text(dict(self.msg, text={"content":text})))
        self.assertIn("私聊", bot.handle_text(dict(self.msg, conversationType="2")))
        self.assertIn("身份", bot.handle_text(dict(self.msg, senderStaffId=None)))
        post.assert_not_called()

    def test_ai(self, post, _):
        msg = dict(self.msg, text={"content": "AI 创建待办 学习 Redis"})
        with patch.object(bot, "ask", return_value="建议草稿") as ask:
            self.assertIn("建议草稿", bot.handle_text(msg))
            self.assertIn("私聊", bot.handle_text(dict(msg, conversationType="2")))
            ask.assert_called_once_with("创建待办 学习 Redis")
            ask.side_effect = bot.ModelError("本地模型响应超时")
            self.assertIn("超时", bot.handle_text(dict(msg, msgId="next")))
        post.assert_not_called()

    def test_permission(self, post, _):
        post.return_value = response({"errcode":60011})
        with self.assertRaisesRegex(DingError,"60011"):
            get_union_id("u","t")

    def test_http(self, post, _):
        post.return_value = response({"code":"Forbidden"},403)
        with self.assertRaisesRegex(DingError,"403"):
            get_access_token()

    def test_unknown(self, post, _):
        post.side_effect = [response({"accessToken":"t","expireIn":7200}),
                            response({"result":{"unionid":"uid"}}),response({})]
        self.assertIn("未收到待办 ID", bot.handle_text(self.msg))
        self.assertIn("不重复", bot.handle_text(self.msg))


if __name__ == "__main__":
    unittest.main()
