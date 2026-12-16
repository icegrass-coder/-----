"""交互式入口：每轮用户输入都经过同一条压缩管线。"""

from __future__ import annotations

import argparse
from pathlib import Path

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from .config import CompactConfig
from .factory import build_agent
from .model import build_chat_models, load_model_settings
from .middleware import ContextCompactMiddleware


def _last_text(messages: list[BaseMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, AIMessage) and isinstance(message.content, str):
            if message.content.strip():
                return message.content
    return "(no text response)"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="s08-compact",
        description="s08 Context Compact：用 LangChain middleware 实现四步上下文压缩",
    )
    parser.add_argument("--workdir", default=".", help="工具操作的根目录（默认当前目录）")
    parser.add_argument("--thread", default="s08", help="checkpointer 线程 id")
    parser.add_argument("--quiet", action="store_true", help="不打印压缩过程日志")
    args = parser.parse_args(argv)

    settings = load_model_settings()
    model, summary_model = build_chat_models(settings)
    workdir = Path(args.workdir).resolve()

    agent, compacting, store = build_agent(
        model=model,
        summary_model=summary_model,
        workdir=workdir,
        config=CompactConfig(),
        verbose=not args.quiet,
    )

    print("s08: Context Compact (LangChain middleware)")
    print(f"  model      : {settings.model}")
    print(f"  summary    : {settings.summary_model}")
    print(f"  endpoint   : {settings.base_url or 'https://api.openai.com/v1'}")
    print(f"  workdir    : {workdir}")
    print(f"  transcripts: {store.transcript_dir}")
    print(f"  tool results: {store.tool_results_dir}")
    print("输入问题回车发送，q 退出。\n")

    config = {"configurable": {"thread_id": args.thread}}
    while True:
        try:
            query = input("\033[36ms08 >> \033[0m")
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not query.strip():
            continue
        if query.strip().lower() in {"q", "quit", "exit"}:
            break

        result = agent.invoke({"messages": [HumanMessage(query)]}, config)
        messages = result["messages"]
        estimate = ContextCompactMiddleware._estimate(messages)
        print()
        print(_last_text(messages))
        print(
            f"\033[90m[state] {len(messages)} messages, ~{estimate} chars; "
            f"compaction events so far: {len(compacting.events)}\033[0m\n"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
