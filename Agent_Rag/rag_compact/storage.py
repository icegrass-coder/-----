"""落盘：大工具结果与完整 transcript。

s08 的核心主张是"可恢复优先"——任何被删掉或缩短的内容都必须先写到磁盘，
并在上下文里留下一个可校验的路径。这里把这件事集中到 ArchiveStore。
"""

from __future__ import annotations

import json
import re
import uuid
from pathlib import Path
from typing import Sequence

from langchain_core.messages import BaseMessage

PERSISTED_PREFIX = "[Earlier tool result saved at "
PERSISTED_TAG = "<persisted-output>"


class ArchiveStore:
    def __init__(self, workdir: Path, transcript_dir: Path, tool_results_dir: Path) -> None:
        self.workdir = Path(workdir).resolve()
        self.transcript_dir = self._resolve(transcript_dir)
        self.tool_results_dir = self._resolve(tool_results_dir)

    def _resolve(self, path: Path) -> Path:
        candidate = Path(path)
        return (self.workdir / candidate if not candidate.is_absolute() else candidate).resolve()

    # ---------- 大工具结果 ----------

    def save_tool_result(self, tool_call_id: str, text: str) -> Path:
        self.tool_results_dir.mkdir(parents=True, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(tool_call_id))[:120] or "unknown"
        path = self.tool_results_dir / f"{safe}_{uuid.uuid4().hex}.txt"
        path.write_text(text, encoding="utf-8")
        return path

    def persisted_path(self, text: str) -> str | None:
        """从占位文本里取回路径，并校验它确实指向本仓库的落盘目录。"""
        candidate: str | None = None
        if text.startswith(PERSISTED_TAG):
            candidate = next(
                (
                    line.removeprefix("Full output: ").strip()
                    for line in text.splitlines()
                    if line.startswith("Full output: ")
                ),
                None,
            )
        if text.startswith(PERSISTED_PREFIX) and text.rstrip().endswith("]"):
            candidate = text.rstrip().removeprefix(PERSISTED_PREFIX).removesuffix("]")

        if not candidate:
            return None
        path = Path(candidate)
        try:
            resolved = path.resolve()
        except OSError:
            return None
        if not resolved.is_relative_to(self.tool_results_dir) or not resolved.is_file():
            return None
        return str(resolved)

    def preview(self, tool_call_id: str, text: str, preview_chars: int) -> str:
        """把超长结果换成"路径 + 预览"，可重复调用（幂等）。"""
        existing = self.persisted_path(text)
        if existing:
            path = Path(existing)
            try:
                body = path.read_text(encoding="utf-8")
            except OSError:
                body = text
        else:
            path = self.save_tool_result(tool_call_id, text)
            body = text
        return (
            f"{PERSISTED_TAG}\nFull output: {path}\n"
            f"Preview:\n{body[:preview_chars]}\n</persisted-output>"
        )

    def reference(self, tool_call_id: str, text: str) -> str:
        """把旧结果换成纯路径引用（micro_compact 用）。"""
        existing = self.persisted_path(text)
        path = existing or str(self.save_tool_result(tool_call_id, text))
        return f"{PERSISTED_PREFIX}{path}]"

    # ---------- transcript ----------

    def write_transcript(self, messages: Sequence[BaseMessage]) -> Path:
        self.transcript_dir.mkdir(parents=True, exist_ok=True)
        path = self.transcript_dir / f"transcript_{uuid.uuid4().hex}.jsonl"
        with path.open("x", encoding="utf-8") as handle:
            for message in messages:
                handle.write(
                    json.dumps(message.model_dump(), default=str, ensure_ascii=False) + "\n"
                )
        return path

    # ---------- 摘要输入 ----------

    def conversation_text(self, messages: Sequence[BaseMessage], limit: int) -> str:
        payload = json.dumps(
            [m.model_dump() for m in messages], default=str, ensure_ascii=False
        )
        if len(payload) <= limit:
            return payload
        head = limit // 4
        tail = limit - head
        return (
            payload[:head]
            + "\n...[middle omitted; full transcript is on disk]...\n"
            + payload[-tail:]
        )
