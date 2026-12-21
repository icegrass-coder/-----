"""离线测试，模拟模型的两次输出，实际运行 Deep Agent 和 Python 工具。"""
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from first_agent import EXAMPLE, build_agent, draft_todo, run_agent


class DemoModel(GenericFakeChatModel):
    def bind_tools(self, tools, **kwargs):
        return self


class FirstAgentTests(unittest.TestCase):
    def test_blocks(self):
        for minutes, count in [(25, 1), (26, 2), (65, 3)]:
            result = draft_todo.invoke({"title": "学习", "minutes": minutes})
            self.assertIn(f"分 {count} 段", result)

    def test_missing_duration(self):
        self.assertIn("补充预计时长", run_agent(None, "整理会议纪要"))

    def test_agent_loop(self):
        model = DemoModel(messages=iter([
            AIMessage(content="", tool_calls=[{
                "name": "draft_todo", "args": {"title": "学习 Redis", "minutes": 65}, "id": "demo",
            }]),
            AIMessage(content="草稿已生成"),
        ]))
        output = io.StringIO()
        with patch("first_agent.course_model", return_value=model), redirect_stdout(output):
            self.assertEqual(run_agent(build_agent(), EXAMPLE), "草稿已生成")
        self.assertEqual(output.getvalue().count("工具返回 draft_todo"), 1)
        self.assertIn("分 3 段", output.getvalue())
