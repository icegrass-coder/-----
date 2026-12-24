"""无需连接钉钉的运行保护测试。"""
import logging
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import bot_runtime
import DingWebServer as bot


class RuntimeTests(unittest.TestCase):
    def test_process_lock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.lock"
            cmd = [sys.executable, "-c",
                   "from bot_runtime import *; import sys\nwith single_instance(Path(sys.argv[1])): pass",
                   str(path)]
            def launch():
                return subprocess.run(cmd, cwd=Path(__file__).parent, capture_output=True, timeout=10)
            with bot_runtime.single_instance(path):
                result = launch()
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f"PID={os.getpid()}".encode(), result.stderr)
            self.assertEqual(launch().returncode, 0)

    def test_sdk_redaction(self):
        for message, level in [("endpoint is %s", logging.INFO),
                               ("reply failed %s", logging.ERROR)]:
            record = logging.LogRecord("dingtalk_stream.client", level, "", 0, message,
                                       ({"ticket": "secret", "sessionWebhook": "secret"},), None)
            record.exc_text = "secret"
            self.assertTrue(bot_runtime.SafeConsole().filter(record))
            self.assertNotIn("secret", logging.Formatter().format(record))

    def test_model_logs(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(bot, "DB", Path(tmp) / "test.db"))
        bot.initialize(bot.DB)
        msg = {"text": {"content": "AI secret"}, "conversationType": "1", "senderStaffId": "test"}
        for value, status in [("ok", "成功"), (bot.ModelError("timeout"), "失败")]:
            with patch.object(bot, "ask", side_effect=[value]), self.assertLogs(bot.log, "INFO") as logs:
                bot.handle_text(msg, "test")
            output = " ".join(logs.output)
            self.assertIn("模型调用开始", output)
            self.assertIn(f"模型调用结束，{status}，耗时", output)
            self.assertNotIn("secret", output)
