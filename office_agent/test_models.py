"""离线切换验证。用假的服务地址和密钥拦截 HTTP 请求。"""
import json
import unittest
from unittest.mock import patch

import httpx2 as httpx
import course_model as cm
from check_model import draft_tool


class ModelTests(unittest.TestCase):
    def setUp(self):
        cm.course_model.cache_clear()
        self.addCleanup(cm.course_model.cache_clear)

    def test_missing_key(self):
        with patch.object(cm, "PROVIDER", "cloud"), patch.object(cm, "_config", {}):
            with self.assertRaisesRegex(cm.ModelError, "CLOUD_API_KEY"):
                cm.ask("测试")

    def test_invalid_provider(self):
        with patch.object(cm, "PROVIDER", "other"):
            with self.assertRaises(cm.ModelError):
                cm.ask("测试")

    def test_cloud(self):
        settings = {"CLOUD_BASE_URL": "https://example.invalid/v1", "CLOUD_API_KEY": "mock-key"}

        def send(client, request, **kwargs):
            self.assertEqual(str(request.url), "https://example.invalid/v1/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer mock-key")
            body = json.loads(request.content)
            self.assertEqual(body["model"], "demo")
            msg = {"role": "assistant", "content": "收到"}
            if body.get("tools"):
                msg["tool_calls"] = [{"id":"call1", "type":"function", "function":{
                    "name":"draft_todo", "arguments":json.dumps({"title":"学习 Redis"})}}]
            return httpx.Response(200, request=request, json={"id":"test","model":"demo",
                "created":1, "object":"chat.completion","choices":[{"index":0,"message":msg,
                "finish_reason":"tool_calls" if "tool_calls" in msg else "stop"}]})

        with (patch.object(cm, "PROVIDER", "cloud"), patch.object(cm, "MODEL", "demo"),
              patch.object(cm, "_config", settings), patch.object(httpx.Client, "send", send)):
            self.assertEqual(cm.ask("测试"), "收到")
            call = cm.chat_message("草稿", [draft_tool])["tool_calls"][0]
            self.assertEqual(call["function"]["arguments"], {"title":"学习 Redis"})

