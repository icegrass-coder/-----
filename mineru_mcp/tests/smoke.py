"""运行 python tests/smoke.py cli 或 http。HTTP 版先启动 start_api.py。"""
import asyncio
import json
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def main(backend):
    assert backend in ("cli", "http")
    params = StdioServerParameters(command=sys.executable,
                                   args=[str(ROOT / f"server_{backend}.py")])
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        tools = await client.list_tools()
        print(backend, [t.name for t in tools.tools], flush=True)
        assert len(tools.tools) == 4

        async def call(name, **kw):
            reply = await client.call_tool(name, kw)
            assert not reply.isError, reply.content
            return reply.structuredContent or json.loads(reply.content[0].text)

        assert (await call("get_document_info", file_path="sample.pdf"))["total_pages"] == 2
        for path in ["../server.py", "../input/../../minerU/test1.py"]:
            assert (await client.call_tool("get_document_info", dict(file_path=path))).isError
        assert (await client.call_tool("parse_document", dict(file_path="sample.pdf", page_range="3"))).isError
        for name, pages, page, expected in [("sample.pdf","2",2,"67890"),("中文测试.png","all",1,"本地文档解析测试")]:
            kw = dict(file_path=name, page_range=pages, tier="standard")
            result = await call("parse_document", **kw)
            doc = result["document_id"]
            print(result, flush=True)
            text = await call("get_parse_result", document_id=doc)
            assert expected in "".join(text["content"].split()), text
            blocks = await call("read_document_pages", document_id=doc, start_page=page)
            assert expected in "".join(blocks["content"].split()), blocks
            assert (await call("parse_document", **kw))["cached"]
            short = await call("get_parse_result", document_id=doc, limit=2)
            assert short["next_offset"] == 2
        print(backend, "PASS", flush=True)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))