"""V3 同题对照。默认使用真实模型和原 Milvus 集合。"""
import argparse
import csv
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

from langchain_core.callbacks import BaseCallbackHandler

from rag_compact.agent import Session, model, profile
from rag_compact.knowledge import ROOT, make_search

QUESTIONS = [
    ("我叫田周，12月20日和父母共3人去峨眉山，预算2000元。旺季门票每人多少钱？", ["160"]),
    ("那淡季我们三个人门票一共多少钱？", ["330"]),
    ("金顶海拔多少米？请用阿拉伯数字。", ["3079"]),
    ("金顶索道往返每人多少钱？", ["120"]),
    ("景区停车场停车费是多少？资料没写就答资料中没有相关内容。", ["资料中没有相关内容"]),
    ("我是谁？出行日期、总人数和预算是多少？用阿拉伯数字回答。", ["田周", "12月20日", "3", "2000"]),
]


class Usage(BaseCallbackHandler):
    def __init__(self):
        self.count = 0

    def on_llm_end(self, response, **kwargs):
        for group in response.generations:
            for g in group:
                self.count += (g.message.usage_metadata or {}).get("input_tokens", 0)


def run(backend, name, dest):
    search = make_search(backend)
    rows = []
    for version in ["v1", "v2"]:
        llm, summary = model(name), model(name)
        main_usage, summary_usage = Usage(), Usage()
        llm.callbacks, summary.callbacks = [main_usage], [summary_usage]
        # 对照时提前触发摘要，避免需要几十轮才能观察。
        config = replace(profile("demo"), context_char_limit=6000) if version == "v2" else None
        session = Session(llm, search, config, summary, verbose=False)
        for i, (question, expected) in enumerate(QUESTIONS, 1):
            prev = main_usage.count + summary_usage.count
            ans, stats = session.ask(question)
            total = main_usage.count + summary_usage.count
            ok = all(x in ans.replace(" ", "").replace(",", "") for x in expected)
            row = dict(version=version, backend=backend, model=name, turn=i, **stats,
                       input_tokens=total-prev, cumulative_input=total,
                       summary_input_total=summary_usage.count, matched=ok,
                       question=question, answer=ans, searches=str(session.evidence))
            rows.append(row)
            print(version, i, stats, "本轮输入", total-prev, "关键词命中", ok, ans[:70], flush=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    with dest.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(dest)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--backend", choices=["local", "milvus", "bm25"], default="milvus")
    ap.add_argument("--model", default="qwen3.5:4b")
    args = ap.parse_args()
    run(args.backend, args.model, ROOT / "runs" / f"comparison-{uuid4().hex[:8]}.csv")

