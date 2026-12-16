"""由 MinerU 自己的 Python 执行，MCP 环境无需安装 mineru。"""
import asyncio
import sys
from mineru.parser import MinerUApiParser
from mineru.parser.writer import FileBasedDataWriter
from settings import URL, TIMEOUT


async def main(source, dest, tier, pages):
    with MinerUApiParser(api_url=URL, tier=tier, include_images=True,
                         poll_timeout_seconds=TIMEOUT - 15) as parser:
        result = await parser.parse_async(source, page_range=pages,
                                          cancel_on_cancel=True)
        result.save(FileBasedDataWriter(dest))


if __name__ == "__main__":
    asyncio.run(main(*sys.argv[1:]))