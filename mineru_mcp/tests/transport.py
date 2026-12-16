"""短暂启动两个 Streamable HTTP 入口，通过 MCP 协议验证工具列表和文档信息。"""
import asyncio
import json
import os
os.environ["NO_PROXY"] = "127.0.0.1,localhost"
import subprocess
import sys
from pathlib import Path
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


async def check(backend, port):
    script = Path(__file__).resolve().parents[1] / f"server_{backend}.py"
    proc = subprocess.Popen([sys.executable, str(script), "--transport", "streamable-http"])
    try:
        for _ in range(60):
            if proc.poll() is not None:
                raise RuntimeError("MCP server startup failed")
            try:
                _, stream = await asyncio.open_connection("127.0.0.1", port)
                stream.close()
                await stream.wait_closed()
                break
            except OSError:
                await asyncio.sleep(0.25)
        async with streamable_http_client(f"http://127.0.0.1:{port}/mcp") as (r, w, _):
            async with ClientSession(r, w) as session:
                await session.initialize()
                assert len((await session.list_tools()).tools) == 4
                result = await session.call_tool("get_document_info", {"file_path":"sample.pdf"})
                assert (result.structuredContent or json.loads(result.content[0].text))["backend"] == backend
                print(backend, "Streamable HTTP PASS")
    finally:
        if proc.poll() is None:
            subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"])


if __name__ == "__main__":
    asyncio.run(check("cli", 8001))
    asyncio.run(check("http", 8002))