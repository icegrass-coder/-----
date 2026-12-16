import asyncio

from mineru.parser import MinerUApiParser
from mineru.parser.writer import FileBasedDataWriter

PDF = r"C:\Users\guaizi\Desktop\教学文档\大模型教学文档\large_model\bigmodel\data\car_info.pdf"


async def main() -> None:
    parser = MinerUApiParser(
        api_url="http://127.0.0.1:8000",
        tier="standard",
        include_images=True,
    )
    result = await parser.parse_async(
        PDF,
        page_range="1-20",
        status_callback=lambda status: print(f"status: {status}"),
        cancel_on_cancel=True,
    )
    print(result.markdown())
    result.save(FileBasedDataWriter(r"./output/test2"))


if __name__ == "__main__":
    asyncio.run(main())