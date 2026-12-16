"""V1 多轮基线 / V2 四步压缩。"""
import argparse
from rag_compact.agent import Session, model, profile
from rag_compact.knowledge import make_search


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--version", choices=["v1", "v2"], default="v2")
    ap.add_argument("--backend", choices=["local", "bm25", "milvus"], default="milvus")
    ap.add_argument("--profile", choices=["demo", "teacher"], default="demo")
    ap.add_argument("--model", default="qwen3.5:4b")
    ap.add_argument("-q", "--question", action="append", help="可重复提供同一会话的多轮问题")
    args = ap.parse_args()
    cfg = profile(args.profile) if args.version == "v2" else None
    session = Session(model(args.model), make_search(args.backend), cfg)
    print(args.version, args.backend, args.profile if cfg else "无压缩", session.directory)
    print("/state 查看摘要及归档，/quit 退出。会话仅在进程内延续。")
    questions = iter(args.question or [])
    while True:
        try:
            q = next(questions) if args.question else input("你 > ").strip()
        except (StopIteration, EOFError, KeyboardInterrupt):
            break
        if q == "/quit":
            break
        if q == "/state":
            state = session.state()
            print(state.get("summary", "暂无摘要"), state.get("archive_note", "暂无归档"))
            continue
        if not q:
            continue
        if args.question:
            print("你 >", q)
        answer, stats = session.ask(q)
        for query, evidence in session.evidence:
            print("检索", query, evidence)
        print("助手 >", answer or "模型返回了空内容", "\n统计", stats, flush=True)


if __name__ == "__main__":
    main()

