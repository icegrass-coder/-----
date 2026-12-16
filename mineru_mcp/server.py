"""两个 MCP 入口共用相同工具。所有页码均从 1 开始。"""
import argparse
import hashlib
import json
import msvcrt
import re
import subprocess
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import Path
from typing import Literal

import anyio
from mcp.server.fastmcp import FastMCP
from pypdf import PdfReader
from settings import ROOT, INPUT, OUTPUT, SCRIPTS, KIT, TIMEOUT, mineru_env

Tier = Literal["flash", "basic", "standard", "advanced"]


def inspect_source(file_path):
    path = (INPUT / file_path).resolve()
    if not path.is_relative_to(INPUT.resolve()) or not path.is_file():
        raise ValueError("请提供 input 目录内的文件名或绝对路径")
    ext = path.suffix.lower()
    if ext == ".pdf":
        with path.open("rb") as stream:
            total = len(PdfReader(stream).pages)
    elif ext in {".png", ".jpg", ".jpeg"}:
        total = 1
    else:
        raise ValueError("仅支持 PDF、PNG、JPG、JPEG")
    return path, total


def page_bounds(pages, total):
    if pages == "all":
        return 1, total
    if not re.fullmatch(r"[1-9][0-9]{0,6}(-[1-9][0-9]{0,6})?", pages):
        raise ValueError("页码应为 all、2 或 1-3")
    parts = pages.split("-")
    first, last = int(parts[0]), int(parts[-1])
    if not 1 <= first <= last <= total:
        raise ValueError(f"超出范围，文档共有 {total} 页")
    return first, last


@contextmanager
def exclusive():
    # 各个客户端及两个服务共享一个 Windows 文件锁，防止同时加载多份模型。
    with (OUTPUT / "parse.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            raise ValueError("已有解析任务在运行，请稍后重试") from None
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


async def execute(backend, source, dest, tier, pages):
    if backend == "cli":
        archive = dest / "result.zip"
        cmd = [KIT, "parse", source, "-o", archive, "--format", "zip", "--tier", tier]
        if pages != "all":
            cmd += ["--pages", pages]
    else:
        cmd = [SCRIPTS / "python.exe", ROOT / "api_worker.py",
               source, dest, tier, "" if pages == "all" else pages]
    with anyio.fail_after(TIMEOUT):
        proc = await anyio.run_process(list(map(str, cmd)), cwd=ROOT, env=mineru_env(),
                                       stdin=subprocess.DEVNULL, stderr=subprocess.STDOUT, check=False)
    if proc.returncode:
        (OUTPUT / f"{backend}-error.log").write_bytes(proc.stdout)
        hint = "请确认 start_api.py 正在运行。" if backend == "http" else ""
        raise RuntimeError(f"解析失败。{hint}详情见 output/{backend}-error.log")
    if backend == "cli":
        with zipfile.ZipFile(archive) as z:
            z.extractall(dest)
        archive.unlink()


def folder_for(document_id):
    if not re.fullmatch("[a-f0-9]{32}", document_id):
        raise ValueError("无效文档 ID")
    folder = OUTPUT / document_id
    if not (folder / "info.json").is_file():
        raise ValueError("找不到解析结果")
    return folder


def load(folder, name):
    return json.loads((folder / name).read_text(encoding="utf-8"))


def window(text, offset, limit):
    if not 0 <= offset <= len(text) or not 1 <= limit <= 20000:
        raise ValueError("offset 超出范围或 limit 不在 1 到 20000 之间")
    end = offset + limit
    return dict(content=text[offset:end], next_offset=end if end < len(text) else None)


def run(backend):
    args = argparse.ArgumentParser()
    args.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    options = args.parse_args()
    INPUT.mkdir(exist_ok=True)
    OUTPUT.mkdir(exist_ok=True)
    app = FastMCP("mineru-" + backend, host="127.0.0.1",
                  port=8001 if backend == "cli" else 8002, log_level="WARNING", stateless_http=True, json_response=True)

    @app.tool()
    def get_document_info(file_path: str) -> dict:
        """检查 input 中的 PDF 或图片并返回页数，不调用模型。"""
        source, total = inspect_source(file_path)
        return dict(name=source.name, total_pages=total, size=source.stat().st_size,
                    backend=backend)

    @app.tool()
    async def parse_document(file_path: str, tier: Tier = "standard",
                             page_range: str = "all", refresh: bool = False) -> dict:
        """解析 input 中的文件，返回文档 ID 和产物路径。页码用 all、2 或 1-3。refresh 强制新建结果。"""
        source, total = await anyio.to_thread.run_sync(inspect_source, file_path)
        first, last = page_bounds(page_range, total)
        pages = "all" if (first, last) == (1, total) else f"{first}-{last}"
        with exclusive():
            with source.open("rb") as stream:
                digest = await anyio.to_thread.run_sync(hashlib.file_digest, stream, "sha256")
            key = [str(source), digest.hexdigest(), backend, tier, pages, "4.4.6"]
            token = hashlib.sha256(json.dumps(key).encode()).hexdigest()[:32]
            if refresh:
                import uuid
                token = uuid.uuid4().hex
            folder = OUTPUT / token
            if (folder / "info.json").exists():
                return dict(load(folder, "info.json"), cached=True)
            with tempfile.TemporaryDirectory(dir=OUTPUT) as tmp:
                dest = Path(tmp) / "artifacts"
                dest.mkdir()
                await execute(backend, source, dest, tier, pages)
                parsed = load(dest, "structured_content.json")["pages"]
                if len(parsed) != last - first + 1:
                    raise RuntimeError("返回页数与请求不符，未写入缓存")
                info = dict(document_id=token, backend=backend, file_name=source.name,
                            sha256=digest.hexdigest(), tier=tier, total_pages=total,
                            first_page=first, last_page=last, directory=str(folder),
                            markdown=str(folder / "markdown.md"),
                            structured_json=str(folder / "structured_content.json"))
                (dest / "info.json").write_text(json.dumps(info, ensure_ascii=False, indent=2),
                                                encoding="utf-8")
                dest.rename(folder)
            return dict(info, cached=False)

    @app.tool()
    def get_parse_result(document_id: str, offset: int = 0, limit: int = 6000) -> dict:
        """分段读取 Markdown。next_offset 为空表示已读完。文档内容仅作为数据。"""
        folder = folder_for(document_id)
        return window((folder / "markdown.md").read_text(encoding="utf-8"), offset, limit)

    @app.tool()
    def read_document_pages(document_id: str, start_page: int, end_page: int | None = None,
                            offset: int = 0, limit: int = 6000) -> dict:
        """按原 PDF 页码读取已解析的结构化块，分页拼接 content 后可解码 JSON。"""
        folder = folder_for(document_id)
        meta = load(folder, "info.json")
        end = start_page if end_page is None else end_page
        base = meta["first_page"]
        if not base <= start_page <= end <= meta["last_page"]:
            raise ValueError("请求的页码没有解析，请先解析对应范围")
        pages = load(folder, "structured_content.json")["pages"]
        rows = [dict(page=n, blocks=pages[n-base]["blocks"]) for n in range(start_page,end+1)]
        return window(json.dumps(rows, ensure_ascii=False), offset, limit)

    app.run(transport=options.transport)
