# 峨眉山多轮 RAG 与上下文压缩

在 model 下打开 PowerShell，使用已有的 Python 3.12+ 虚拟环境。如果另建环境，先用 pip install -r test20261216/requirements.txt 安装依赖。

## 快速运行

```powershell
# V1 多轮 Agent，保留历史，不压缩
.\.venv\Scripts\python.exe test20261216\chat.py --version v1

# V2 四步压缩，默认教学阈值
.\.venv\Scripts\python.exe test20261216\chat.py

# V2 老师的原始阈值
.\.venv\Scripts\python.exe test20261216\chat.py --profile teacher

# V3 新建两个独立会话，自动执行同一组六轮问答
.\.venv\Scripts\python.exe test20261216\compare.py

# 离线验证，无需 Docker 或 Ollama
.\.venv\Scripts\python.exe test20261216\test_offline.py
```

交互时每行输入一个问题。输入 `/state` 查看当前摘要和归档提示，输入 `/quit` 退出。可以尝试下面的一组连续问题。

1. 我叫田周，12月20日和父母共3人去峨眉山，预算2000元。旺季门票每人多少钱？
2. 那淡季我们三个人一共多少钱？
3. 请调用 compact 工具压缩历史。
4. /state
5. 我叫什么，什么时候去，一共几人，预算多少？
6. 景区停车场怎么收费？

也可使用重复的 -q 参数在同一进程内连续提问。

```powershell
.\.venv\Scripts\python.exe test20261216\chat.py --backend local -q "我叫田周，同行共3人，旺季门票多少钱？" -q "淡季我们三个人呢？" -q "请调用compact工具压缩历史" -q "/state"
```

## 服务与数据

问答和摘要共用本机 Ollama 地址 http://127.0.0.1:11434，默认 qwen3.5:4b，关闭思考输出，配置 num_ctx=8192。模型需支持工具调用。聊天和对照均支持 --model 与 --backend。

| 后端 | 读取方式 | 依赖 |
|---|---|---|
| milvus（默认） | 原有 travel_knowledge_base_chapter 集合，COSINE Top 3 | 本机19530端口及 qwen3-embedding:0.6b |
| local | 读取本目录 Word 文档，在内存中建立余弦检索索引 | qwen3-embedding:0.6b，无需 Docker |
| bm25 | 本目录 Word 文档、jieba 分词和 BM25，过滤零分结果 | 检索可离线，聊天仍需要生成模型 |

现有 Docker 容器停止时可使用 `docker start milvus-etcd milvus-minio milvus-standalone`。本项目不重建原集合。如果集合不存在，请选择 local。修改本目录 Word 后重启 local 或 bm25 可重新加载，原 Milvus 集合不会自动更新。

## 代码对应关系

- [knowledge.py](rag_compact/knowledge.py) 提取 12 月 11 日的章节切分、中文检索和 Milvus 查询。为便于独立运行，直接用 python-docx 识别 Heading 1，保留原有 500/75 切分和 50 字过滤。不同解析器可能产生不同检索排序。
- [agent.py](rag_compact/agent.py) 结合原 test3.py 的工具调用和 rag_answer_demo.py 的问答规则。每个 Session 独享 InMemorySaver、thread_id 和归档目录。仅把本轮用户消息传给 Agent，历史由检查点恢复。模型自行决定工具调用，因此部分追问会沿用上一轮证据。
- [middleware.py](rag_compact/middleware.py)、[config.py](rag_compact/config.py)、[storage.py](rag_compact/storage.py) 来自 12 月 15 日课堂项目。本目录无需导入原项目。摘要提示词改为旅游场景，滚动摘要带上前一份摘要，本轮压缩后不再暴露 compact 工具以避免循环。压缩异常重试时优先使用新摘要。工具结果文件名附加随机 ID，避免重复调用覆盖原文。
- [test_offline.py](test_offline.py) 使用脚本模型，覆盖落盘预览、真实 BM25 多轮裁剪、工具消息配对、旧结果引用、超限预览、主动压缩、归档读取限制、异常重试。离线测试不衡量生成质量。

## 观察四步压缩

| 动作 | teacher | demo |
|---|---|---|
| budget | 最新一批工具结果超过200000字符，优先处理大于30000字符的单条结果 | 3000 / 1000 |
| snip | 消息达到50条，裁剪到约30条 | 30 → 约18 |
| micro / fit | 消息序列化后超过50000字符，先保留最近3条已使用结果，再按需压缩更多结果 | 8000字符，保留最近2条已使用结果 |
| compact_history | 仍超限或工具请求时，保存当前消息，摘要并保留最后一条用户消息 | 同左 |

micro 与 fit 尝试降至预算的80%。snip 仅归档中段，不会自动把中段写进摘要。摘要和归档提示在调用模型时注入系统消息。模型报上下文过长时，尝试摘要早期历史，并保留最近约5条消息重试一次。

阈值按序列化字符估算，仅在模型调用前检查。最终回答可能让当前显示的字符数超过阈值。该预算不含系统提示、摘要、工具定义，也不保证满足模型 Token 上限。老师阈值可能高于当前模型的实际可用窗口，建议先用 demo。摘要由模型生成，关键日期、价格和人数应核对原文。

归档按会话分开保存于 runs/<会话ID>/.transcripts 和 .task_outputs/tool-results，read_archive 只读本会话两个归档目录中的文件。程序退出时内存检查点释放，归档保留在磁盘，不会自动恢复对话。归档和运行生成的 CSV 可能包含个人信息，已在本目录忽略 runs/。

## 六轮实测

[本次真实对照明细](comparison.csv) 使用现有 Milvus 集合和 qwen3.5:4b。运行 compare.py 会在 runs 下另存新 CSV，V2 为便于观察将字符阈值设为6000。每轮包含问题、答案、检索词、章节、分数、耗时和模型上报的输入 Token。

| 组别 | 最终消息数 | 消息字符 | 摘要字符 | 摘要调用 | 检索调用 | 累计输入 Token |
|---|---:|---:|---:|---:|---:|---:|
| V1 | 16 | 8520 | 0 | 0 | 2 | 10075 |
| V2 | 10 | 6036 | 117 | 1 | 4 | 16195 |

第四轮 V2 自动摘要。两组都答出了淡季3人330元，停车费无资料，最后正确复述了姓名、出行日期、人数及预算。matched 仅检查关键词，不能代替人工判分。chars 是当前检查点的消息 JSON 字符数，单列 summary_chars。input_tokens 包含本轮主模型和摘要模型上报的输入量，summary_input_total 是其中累计的摘要输入量，不含 Embedding。

本次 V2 末轮消息占用下降约29%，但额外消耗3283个摘要输入 Token，且两组可用工具和实际检索次数不同。这个实验展示短会话中的实际开销，不能据此推算长期节省比例。

