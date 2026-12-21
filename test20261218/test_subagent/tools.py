"""示例用到的真实工具：读取本项目内的文件、用 jieba 提取关键词。

两个工具都不依赖任何外部服务或密钥，`uv sync` 之后就能直接跑。
"""

from pathlib import Path

import jieba.analyse

PROJECT_DIR = Path(__file__).resolve().parent.parent


def read_project_file(relative_path: str, max_chars: int = 4000) -> str:
    """读取本项目内一个文本文件的内容，用于分析 README、配置等真实文件。

    Args:
        relative_path: 相对项目根目录的路径，例如 "README.md" 或 "pyproject.toml"。
            不接受绝对路径或包含 ".." 的路径。
        max_chars: 返回内容的最大字符数，超出部分会被截断并提示。
    """
    candidate = Path(relative_path)
    if candidate.is_absolute() or ".." in candidate.parts:
        return f"错误：不允许访问项目目录之外的路径（{relative_path}）。"

    target = (PROJECT_DIR / candidate).resolve()
    if target != PROJECT_DIR and PROJECT_DIR not in target.parents:
        return f"错误：路径超出项目目录（{relative_path}）。"
    if not target.is_file():
        return f"错误：文件不存在（{relative_path}）。"

    text = target.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        return text[:max_chars] + f"\n\n[内容超过 {max_chars} 字，已截断]"
    return text


def extract_keywords(text: str, top_k: int = 8) -> str:
    """用 jieba 的 TF-IDF 算法从一段文本中提取关键词。

    Args:
        text: 待分析的原文，中文或中英混排均可。
        top_k: 返回的关键词数量上限。
    """
    if not text.strip():
        return "（空文本，没有可提取的关键词）"
    keywords = jieba.analyse.extract_tags(text, topK=top_k)
    return "、".join(keywords) if keywords else "（未能提取出关键词）"
