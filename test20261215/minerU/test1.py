from mineru.parser import MinerUApiParser
from mineru.parser.writer import FileBasedDataWriter

parser = MinerUApiParser(
    api_url="http://127.0.0.1:8000",
    tier="standard",
    include_images=True,
)
result = parser.parse(r"C:\Users\guaizi\Desktop\教学文档\大模型教学文档\large_model\bigmodel\data\car_info.pdf", page_range="1-20")
print(result.markdown())

result.save(FileBasedDataWriter(r"./output/test2"))