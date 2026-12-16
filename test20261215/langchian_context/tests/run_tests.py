"""离线验证：四步压缩每个环节 + 端到端 agent 运行。

运行：uv run python tests/run_tests.py
"""

from __future__ import annotations

import contextlib
import shutil
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    RemoveMessage,
    ToolMessage,
)

from fake_model import ScriptedChatModel
from s08_compact import (
    ArchiveStore,
    CompactConfig,
    ContextCompactMiddleware,
    build_agent,
)
from s08_compact.config import COMPACT_MARKER

TMP_ROOT = Path(__file__).resolve().parent.parent / ".tmp_tests"
RESULTS: list[tuple[str, bool, str]] = []


@contextlib.contextmanager
def temp_workspace():
    TMP_ROOT.mkdir(exist_ok=True)
    path = Path(tempfile.mkdtemp(dir=TMP_ROOT))
    try:
        yield path
    finally:
        shutil.rmtree(path, ignore_errors=True)


def apply_update(original: list, update: dict | None) -> list:
    """模拟 add_messages：先删除，再按 id 原地替换，最后追加新消息。"""
    if not update:
        return list(original)
    payload = update.get("messages", [])
    removed = {m.id for m in payload if isinstance(m, RemoveMessage)}
    incoming = {m.id: m for m in payload if not isinstance(m, RemoveMessage)}
    result = []
    for message in original:
        if message.id in removed:
            continue
        result.append(incoming.pop(message.id, message))
    result.extend(incoming.values())
    return result


def check(name: str):
    def decorator(fn):
        try:
            detail = fn() or ""
            RESULTS.append((name, True, str(detail)))
        except Exception as error:  # noqa: BLE001
            RESULTS.append((name, False, f"{type(error).__name__}: {error}"))
            traceback.print_exc()
        return fn

    return decorator


def make_middleware(root: Path, **overrides):
    config = CompactConfig(**overrides)
    store = ArchiveStore(root, config.transcript_dir, config.tool_results_dir)
    summary_model = ScriptedChatModel(script=[AIMessage(content="SUMMARY::state of play")])
    return (
        ContextCompactMiddleware(
            summary_model=summary_model, store=store, config=config, verbose=False
        ),
        store,
    )


def base_messages(count: int) -> list:
    messages = []
    for index in range(count):
        if index % 2 == 0:
            messages.append(HumanMessage(content=f"user turn {index}", id=f"h{index}"))
        else:
            messages.append(AIMessage(content=f"assistant turn {index}", id=f"a{index}"))
    return messages


# ---------------------------------------------------------------- ① budget


@check("① tool_result_budget: 超大结果落盘、留预览、顺序不变")
def test_budget():
    with temp_workspace() as tmp:
        mw, store = make_middleware(
            Path(tmp), batch_char_limit=100, large_result_char_limit=50, preview_chars=20
        )
        messages = [
            HumanMessage(content="go", id="h1"),
            AIMessage(
                content="", id="a1",
                tool_calls=[{"name": "bash", "args": {}, "id": "call_big"}],
            ),
            ToolMessage(content="X" * 5000, tool_call_id="call_big", id="t1"),
        ]
        update = mw.before_model({"messages": messages}, None)
        assert update is not None, "应当产生更新"
        final = apply_update(messages, update)
        assert [m.id for m in final] == ["h1", "a1", "t1"], f"顺序被破坏: {[m.id for m in final]}"

        patched = final[-1]
        assert isinstance(patched.content, str)
        assert patched.content.startswith("<persisted-output>"), "应当是转存占位"
        assert patched.content.count("X") <= 20, "预览不应超过 20 字符"
        saved = store.persisted_path(patched.content)
        assert saved and Path(saved).is_file(), "落盘文件必须存在"
        assert Path(saved).read_text(encoding="utf-8") == "X" * 5000
        return f"persisted={Path(saved).name}"


# ------------------------------------------------------------------ ② snip


@check("② snip_compact: 归档中段、不切断 tool_call/tool_result、顺序保持")
def test_snip():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp), snip_trigger=20, snip_target=10, snip_head=3)
        messages = base_messages(24)
        messages.append(
            AIMessage(content="", id="a99", tool_calls=[{"name": "bash", "args": {}, "id": "c99"}])
        )
        messages.append(ToolMessage(content="tail result", tool_call_id="c99", id="t99"))

        update = mw.before_model({"messages": messages}, None)
        final = apply_update(messages, update)
        assert len(final) <= 10, f"保留条数应 <= 10，实际 {len(final)}"
        for index, message in enumerate(final):
            if isinstance(message, ToolMessage):
                assert index > 0 and getattr(final[index - 1], "tool_calls", None), "出现孤立 tool_result"
        assert final[-1].id == "t99", "最新消息必须保留"
        note = update["archive_note"]
        assert "archived at" in note
        path = Path(note.split("archived at ", 1)[1])
        assert path.is_file(), "transcript 必须存在"
        return f"kept={len(final)} transcript={path.name}"


# ----------------------------------------------------------------- ③ micro


@check("③ micro_compact: 旧结果换成可恢复路径，最近 3 条保持完整")
def test_micro():
    with temp_workspace() as tmp:
        mw, store = make_middleware(
            Path(tmp),
            context_char_limit=6000,
            keep_recent_results=3,
            batch_char_limit=10**9,
        )
        messages = [HumanMessage(content="go", id="h0")]
        for index in range(6):
            messages.append(
                AIMessage(
                    content="", id=f"a{index}",
                    tool_calls=[{"name": "bash", "args": {}, "id": f"c{index}"}],
                )
            )
            messages.append(ToolMessage(content="Y" * 800, tool_call_id=f"c{index}", id=f"t{index}"))
        messages.append(AIMessage(content="finished", id="final"))

        update = mw.before_model({"messages": messages}, None)
        final = apply_update(messages, update)
        results = [m for m in final if isinstance(m, ToolMessage)]
        shortened = [m for m in results if str(m.content).startswith("[Earlier tool result saved at ")]
        assert shortened, "应当有旧结果被替换"
        assert len(results) - len(shortened) >= 3, "最近 3 条必须完整"
        assert "summary" not in (update or {}), "这一步不应触发摘要"
        for message in shortened:
            path = store.persisted_path(str(message.content))
            assert path and Path(path).is_file(), "路径必须可校验"
        return f"shortened={len(shortened)} kept_full={len(results) - len(shortened)}"


# ------------------------------------------------------------ ④ compact


@check("④ compact_history: 只留最后一条用户消息，摘要进 state")
def test_compact_history():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp), context_char_limit=200, target_ratio=0.5)
        messages = base_messages(8)
        update = mw.before_model({"messages": messages}, None)
        final = apply_update(messages, update)
        assert len(final) == 1, f"只应保留 1 条，实际 {len(final)}"
        assert isinstance(final[0], HumanMessage), "保留的必须是用户消息"
        assert final[0].id == "h6", f"应保留最后一条用户消息，实际 {final[0].id}"
        assert update["summary"] == "SUMMARY::state of play"
        assert "full transcript at" in update["archive_note"]
        return f"kept={final[0].content!r}"


# ------------------------------------------------------- compact 工具语义


@check("compact 工具：标记不立即压缩，下一轮 before_model 才触发")
def test_compact_tool_trigger():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp), context_char_limit=10**9)
        messages = [
            HumanMessage(content="phase 1", id="h1"),
            AIMessage(content="ok", id="a1"),
            HumanMessage(content="phase 2", id="h2"),
            AIMessage(content="", id="a2", tool_calls=[{"name": "compact", "args": {}, "id": "c1"}]),
            ToolMessage(content=COMPACT_MARKER, tool_call_id="c1", id="t1"),
        ]
        update = mw.before_model({"messages": messages}, None)
        assert update is not None and "summary" in update, "标记应触发压缩"
        final = apply_update(messages, update)
        assert len(final) == 1 and isinstance(final[0], HumanMessage)
        return "marker -> compact_history"


@check("小上下文时是空操作（不产生更新、不调摘要）")
def test_noop():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp))
        messages = [HumanMessage(content="hi", id="h1"), AIMessage(content="hello", id="a1")]
        assert mw.before_model({"messages": messages}, None) is None
        return "no update"


# --------------------------------------------------------- reactive 补救


@check("reactive_compact: prompt too long 时缩小视图并重试一次")
def test_reactive():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp), keep_recent_messages=2)
        from langchain.agents.middleware import ModelRequest

        messages = base_messages(6)
        request = ModelRequest(
            model=None,
            messages=messages,
            system_message=None,
            tool_choice=None,
            tools=[],
            response_format=None,
            state={},
            runtime=None,
        )
        calls = {"n": 0, "seen": 0}

        def handler(req):
            calls["n"] += 1
            calls["seen"] = len(req.messages)
            if calls["n"] == 1:
                raise RuntimeError("Error code: 400 - prompt is too long: 250000 tokens")
            return AIMessage(content="ok")

        result = mw.wrap_model_call(request, handler)
        assert calls["n"] == 2, f"应重试一次，实际 {calls['n']} 次"
        assert calls["seen"] <= 3, f"重试时应只带少量消息，实际 {calls['seen']}"
        assert mw._reactive_summary, "补救时应生成摘要"
        return f"retries={calls['n']} kept={calls['seen']}"


# --------------------------------------------------------------- 端到端


@check("端到端：agent 跑通工具调用，history 经 checkpointer 累积")
def test_end_to_end():
    with temp_workspace() as tmp:
        root = Path(tmp)
        (root / "a.txt").write_text("hello from file", encoding="utf-8")
        model = ScriptedChatModel(
            script=[
                AIMessage(
                    content="",
                    tool_calls=[{"name": "read_file", "args": {"path": "a.txt"}, "id": "c1"}],
                ),
                AIMessage(content="read it"),
                AIMessage(content="second answer"),
            ]
        )
        summary_model = ScriptedChatModel(script=[AIMessage(content="S")])
        agent, mw, store = build_agent(
            model=model, summary_model=summary_model, workdir=root, verbose=False
        )
        config = {"configurable": {"thread_id": "t1"}}
        first = agent.invoke({"messages": [HumanMessage(content="read a.txt")]}, config)
        messages = first["messages"]
        assert isinstance(messages[-1], AIMessage) and messages[-1].content == "read it"
        assert any("hello from file" in str(m.content) for m in messages if isinstance(m, ToolMessage))

        second = agent.invoke({"messages": [HumanMessage(content="again")]}, config)
        assert len(second["messages"]) > len(messages), "checkpointer 应累积历史"
        return f"messages={len(messages)} -> {len(second['messages'])}"


@check("端到端：agent 里的 compact 工具会真正压缩 state")
def test_compact_tool_through_agent():
    with temp_workspace() as tmp:
        root = Path(tmp)
        model = ScriptedChatModel(
            script=[
                AIMessage(content="phase one done"),
                AIMessage(
                    content="",
                    tool_calls=[{"name": "compact", "args": {}, "id": "c9"}],
                ),
                AIMessage(content="phase two"),
            ]
        )
        summary_model = ScriptedChatModel(script=[AIMessage(content="PHASE1 SUMMARY")])
        agent, mw, store = build_agent(
            model=model, summary_model=summary_model, workdir=root, verbose=False
        )
        config = {"configurable": {"thread_id": "t2"}}
        agent.invoke({"messages": [HumanMessage(content="first")]}, config)
        result = agent.invoke({"messages": [HumanMessage(content="second")]}, config)

        assert any("[auto compact]" in event for event in mw.events), mw.events
        assert len(result["messages"]) == 2, f"压缩后应只剩 2 条，实际 {len(result['messages'])}"
        assert isinstance(result["messages"][0], HumanMessage)
        assert result["messages"][0].content == "second"
        return f"messages={len(result['messages'])}, events={len(mw.events)}"


@check("wrap_model_call: 无 system_prompt 时也能注入（system_message 可能为 None）")
def test_inject_without_system():
    with temp_workspace() as tmp:
        mw, store = make_middleware(Path(tmp))
        from langchain.agents.middleware import ModelRequest

        request = ModelRequest(
            model=None,
            messages=[HumanMessage(content="hi")],
            system_message=None,
            tool_choice=None,
            tools=[],
            response_format=None,
            state={"summary": "S", "archive_note": "N"},
            runtime=None,
        )
        injected = mw._inject(request)
        assert injected.system_message is not None
        text = str(injected.system_message.text)
        assert "S" in text and "N" in text
        return "injected without base system"


@check("model.py: 能构造 ChatOpenAI（不联网）")
def test_chat_openai():
    from s08_compact.model import ModelSettings, build_chat_models

    settings = ModelSettings(
        api_key="sk-test",
        base_url="https://example.invalid/v1",
        model="gpt-test",
        summary_model="gpt-test-mini",
        temperature=0,
    )
    primary, summary = build_chat_models(settings)
    assert primary.model_name == "gpt-test"
    assert summary.model_name == "gpt-test-mini"
    assert str(summary.openai_api_base).rstrip("/") == "https://example.invalid/v1"
    return f"base_url={summary.openai_api_base}"


def main() -> int:
    total = len(RESULTS)
    passed = sum(1 for _, ok, _ in RESULTS if ok)
    print("\n" + "=" * 76)
    for name, ok, detail in RESULTS:
        print(f"[{'PASS' if ok else 'FAIL'}] {name}")
        if detail:
            print(f"       {detail}")
    print("=" * 76)
    print(f"{passed}/{total} passed")
    return 0 if passed == total else 1


if __name__ == "__main__":
    raise SystemExit(main())
