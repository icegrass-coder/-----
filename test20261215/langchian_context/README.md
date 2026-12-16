# s08 Context Compact · LangChain `create_agent` 中间件版

把 `learn-claude-code/s08_context_compact` 的四步上下文压缩，改写成 LangChain 1.x
的 agent 中间件。客户端用 **OpenAI 兼容接口**，因此任何 OpenAI 风格的网关都能用。

## 快速开始

```bash
cd E:\Desktop\langchian_s08

# 1. 填写 .env（API Key / 端点 / 模型名）
notepad .env

# 2. 依赖已经装好（uv 创建的 .venv）；如需重建：
uv sync

# 3. 运行
uv run python -m s08_compact
```

`.env` 里需要三项：

| 变量 | 说明 |
| --- | --- |
| `OPENAI_API_KEY` | 你的 Key |
| `OPENAI_BASE_URL` | OpenAI 兼容端点，如 `https://api.openai.com/v1` |
| `OPENAI_MODEL` | 主模型名 |
| `OPENAI_SUMMARY_MODEL` | 可选，压缩摘要用的便宜模型；留空复用主模型 |

## 四步压缩落在哪里

```
before_model（每次模型调用前）
  ① _tool_result_budget   最新一批 tool_result 超 200k 字符：最大的落盘，留路径 + 2000 字预览
  ② _snip                消息数 >= 50：写 transcript，保留头 3 + 尾 26（不切断 tool_call/result）
  ③ _micro_compact       估算 > 50k：已读旧结果换成 [Earlier tool result saved at ...]，保留最近 3 条
     _fit_tool_results   仍超限：未读的巨型结果也落盘，留 1000 字预览
  ④ _compact_history     仍超限或模型调用 compact：写 transcript + 模型摘要，只留最后一条用户消息

wrap_model_call
  _inject            归档提示 / 摘要注入 system prompt（不进 messages）
  reactive_compact   捕获 prompt-too-long，缩小视图重试一次
```

对应实现见 `s08_compact/middleware.py`，阈值见 `s08_compact/config.py`。

## 和原版 s08 的三处结构性差异

1. **持久化裁剪必须发 `RemoveMessage`。**
   原版 `messages[:] = prepare(...)` 直接换掉列表；LangGraph 的 state 由
   `add_messages` reducer 管理，想缩小列表只能显式删除，否则只是"这次调用看到的视图变了"，
   state 仍无限增长。同 id 的内容替换**不能**先删再补，否则消息会被挪到列表末尾。

2. **归档提示和摘要放进 system prompt，而不是塞进 messages。**
   原版要在 messages 里插一条 `[Compacted]` 用户消息，因为 `tool_result` 也是 `role=user`，
   容易和"当前请求"混淆。这里改为 `<context-note>` / `<conversation-summary>` 注入 system，
   真实用户消息保持原样，语义更干净。

3. **`compact` 工具只留标记，压缩由下一轮 `before_model` 完成。**
   这样天然满足"整批工具执行完再压缩"，不会在批次中途删消息，也不会重复执行已有副作用。
   工具语义没变，但不再需要手动补 `tool_result`。

## 目录结构

```
s08_compact/
  config.py      阈值（与 s08 默认值一致：200k / 30k / 50k / 50→30）
  storage.py     落盘：.task_outputs/tool-results/ 与 .transcripts/*.jsonl
  middleware.py  ContextCompactMiddleware：四步 + reactive + 注入
  tools.py       bash / read_file / write_file / edit_file / glob / compact
  model.py       从 .env 构造 ChatOpenAI
  factory.py     组装 agent（含 InMemorySaver）
  main.py        CLI
tests/
  fake_model.py  脚本化模型，离线可跑
  run_tests.py   11 个用例，uv run python tests/run_tests.py
```

## 验证

```bash
uv run python tests/run_tests.py
```

离线即可跑完，覆盖：大结果转存、中段归档与配对保护、旧结果替换、摘要压缩、
compact 工具语义、reactive 补救、端到端 agent、以及 `system_message` 为 None 的注入。

## 观察到什么

运行后可以检查两个目录：

- `.task_outputs/tool-results/`：被转存的大工具结果，文件名是 `tool_call_id`
- `.transcripts/`：每次压缩前的完整历史（JSONL）

终端里会打印 `[budget] / [snip] / [micro] / [auto compact] / [reactive compact]`，
每轮结束还会打印当前 state 的消息数与估算字符数。

## 已知限制（教学实现）

- `InMemorySaver` 只在进程内存里，退出即丢；换 `SqliteSaver` 才能跨重启续跑。
- 阈值和估算都基于**字符数**（与原版一致），只是 token 的近似值，所以保留了
  `reactive_compact` 兜底。想更准可换 `langchain_core.messages.utils.count_tokens_approximately`。
- `reactive_compact` 只缩小**本次调用**的视图，不做持久化；真正的持久化会在下一轮
  `before_model` 里完成，属于有意为之的简化。
- 每个进程只有一个 `thread_id` 时最稳；多线程并发共享同一个 middleware 实例需要自行加锁。

## 版本

`langchain 1.6.0` / `langchain-core 1.9.4` / `langchain-openai 1.8.9` / `langgraph 1.3.3`，
Python 3.11。
