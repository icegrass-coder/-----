"""与 s08_context_compact 对齐的阈值配置。

所有阈值沿用 s08 的默认值（字符数，而非 token），方便和教程逐条对照。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

# compact 工具返回这个标记；中间件在下一轮 before_model 里识别它，
# 从而保证"整批工具执行完再压缩"（对齐 s08 的 compact_requested 语义）。
COMPACT_MARKER = "[compact-requested]"


@dataclass(frozen=True)
class CompactConfig:
    # ① tool_result_budget：只处理"最新一批"工具结果
    batch_char_limit: int = 200_000
    large_result_char_limit: int = 30_000
    preview_chars: int = 2_000

    # ② snip_compact：消息条数触发/目标，保留开头若干条作为"任务起点"
    snip_trigger: int = 50
    snip_target: int = 30
    snip_head: int = 3

    # ③ micro_compact / fit_tool_results
    context_char_limit: int = 50_000
    target_ratio: float = 0.8
    keep_recent_results: int = 3

    # ④ compact_history / reactive_compact
    summary_input_char_limit: int = 80_000
    keep_recent_messages: int = 5
    reactive_max_retries: int = 1

    # 落盘位置（相对 workdir）
    transcript_dir: Path = Path(".transcripts")
    tool_results_dir: Path = Path(".task_outputs") / "tool-results"

    @property
    def target_chars(self) -> int:
        """压缩目标：留 20% 余量，避免下一轮又立刻超限。"""
        return int(self.context_char_limit * self.target_ratio)

    def validate(self) -> None:
        if self.snip_head + 1 >= self.snip_target:
            raise ValueError("snip_target 必须明显大于 snip_head")
        if not 0 < self.target_ratio <= 1:
            raise ValueError("target_ratio 应在 (0, 1] 区间")
        if self.keep_recent_results < 1:
            raise ValueError("keep_recent_results 至少为 1")
