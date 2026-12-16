"""离线检查压缩动作与真实 BM25 工具。使用脚本模型，不测生成质量。"""
import tempfile
import unittest
from pathlib import Path

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph.message import add_messages

from rag_compact.agent import Session
from rag_compact.config import CompactConfig
from rag_compact.fake_model import ScriptedChatModel
from rag_compact.knowledge import make_search, chapters
from rag_compact.middleware import ContextCompactMiddleware
from rag_compact.storage import ArchiveStore


def call(name, args, i):
    return AIMessage(content="", tool_calls=[dict(name=name, args=args, id=str(i))])


class Offline(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.summary = ScriptedChatModel(script=[AIMessage(content="田周，三人出行")])

    def pipeline(self, **kw):
        c = CompactConfig(**kw)
        store = ArchiveStore(self.root, c.transcript_dir, c.tool_results_dir)
        return ContextCompactMiddleware(self.summary, store, c, False)

    def test_budget(self):
        m = self.pipeline(batch_char_limit=500, large_result_char_limit=300, preview_chars=20)
        text = "资料" * 500
        msgs = add_messages([], [call("search", {}, 1), ToolMessage(content=text, tool_call_id="1")])
        new = add_messages(msgs, m.before_model({"messages": msgs}, None)["messages"])
        path = m.store.persisted_path(new[-1].content)
        self.assertEqual(Path(path).read_text(encoding="utf8"), text)
        self.assertLess(len(new[-1].content), 500)

    def test_snip_with_real_bm25(self):
        self.assertEqual(len(chapters()), 10)
        search = make_search("bm25")
        self.assertIn("门票", search("旺季门票多少钱")[0][0].metadata["chapter"])
        for enabled in (False, True):
            script = []
            for i in range(15):
                script.extend([call("search_emeishan", {"query": "旺季门票多少钱"}, i),
                               AIMessage(content="模拟回答")])
            s = Session(ScriptedChatModel(script=script), search, CompactConfig() if enabled else None,
                        self.summary, self.root, False)
            for _ in range(15):
                s.ask("旺季门票多少钱")
            msgs = s.state()["messages"]
            if enabled:
                self.assertLess(len(msgs), 50)
                self.assertIn("archived", s.state()["archive_note"])
                self.assertTrue(list(s.middleware.store.transcript_dir.glob("*.jsonl")))
                for j, msg in enumerate(msgs):
                    if isinstance(msg, ToolMessage):
                        self.assertEqual(msg.tool_call_id, msgs[j-1].tool_calls[0]["id"])
            else:
                self.assertEqual(len(msgs), 60)

    def test_micro_and_fit(self):
        m = self.pipeline(context_char_limit=3200, keep_recent_results=1)
        msgs = []
        for i in range(2):
            msgs.extend([call("search", {}, i), ToolMessage(content="长"*4000, tool_call_id=str(i)),
                         AIMessage(content="已读")])
        micro, changed = m._micro_compact(msgs)
        self.assertTrue(changed)
        self.assertTrue(m.store.persisted_path(micro[1].content))
        self.assertEqual(micro[4].content, msgs[4].content)
        fit, changed = m._fit_tool_results(micro)
        self.assertTrue(changed)
        self.assertLess(len(fit[4].content), 1500)

    def test_compact_and_archive(self):
        script = [AIMessage(content="好的"), call("compact", {}, 1), AIMessage(content="已完成")]
        s = Session(ScriptedChatModel(script=script), None, CompactConfig(), self.summary, self.root, False)
        s.ask("田周，三人出行")
        _, stats = s.ask("压缩历史")
        self.assertEqual(stats["messages"], 2)
        self.assertEqual(stats["summaries"], 1)
        self.assertIn("田周", s.state()["summary"])
        tool = next(t for t in s.tools if t.name == "read_archive")
        self.assertIn("仅可", tool.invoke({"path": __file__}))
        archive = next(s.middleware.store.transcript_dir.glob("*.jsonl"))
        self.assertIn("田周", tool.invoke({"path": str(archive)}))

    def test_reactive(self):
        from langchain.agents.middleware import ModelRequest
        m = self.pipeline()
        msgs = [HumanMessage(content=str(i)) for i in range(10)]
        req = ModelRequest(model=self.summary, messages=msgs, state={"messages": msgs}, tools=[])
        counts = []

        def handler(view):
            counts.append(len(view.messages))
            if len(counts) == 1:
                raise ValueError("context_length_exceeded")
            return "ok"

        self.assertEqual(m.wrap_model_call(req, handler), "ok")
        self.assertEqual(counts, [10, 5])


if __name__ == "__main__":
    unittest.main(verbosity=2)

