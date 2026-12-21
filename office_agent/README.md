# 钉钉办公助手 · 四课实验

[前四课接口手册与排错记录](docs/01-04-dingtalk.md)

在 PowerShell 进入 `C:\Users\33633\Desktop\model\office_agent`。下面都使用本目录的解释器，不需要激活脚本。凭证来自同目录的 `.env`。若已在后台重置密钥，更新 DINGDING_SECRET 后重启机器人。禁止分享凭证、完整日志或带查询参数的请求 URL。

## 1. 获取应用凭证

[钉钉官方文档](https://open.dingtalk.com/document/development/obtain-orgapp-token) · [本地接口说明](docs/01-token.md) · [代码](get_access_token.py)

```powershell
.\.venv\Scripts\python.exe .\get_access_token.py
```

从文件末尾的入口开始阅读，依次进入 get_access_token、credentials、post_json，再看返回的两个值。只有有效期会打印。后两课会自己取凭证，不需要复制 Token。

## 2. 从本人私聊取 UserId，再换取 UnionId

[钉钉查询用户详情](https://open.dingtalk.com/document/development/query-user-details) · [消息入口](DingWebServer.py) · [代码](get_user_info.py)

在原终端用 Ctrl+C 停掉旧版机器人。只运行一个实例。

```powershell
.\.venv\Scripts\python.exe .\DingWebServer.py
```

私聊发送 **我的ID**。handle_text 读取 senderStaffId 并回复 UserId。仅复制值，保留前导零。用 Ctrl+C 暂停机器人，再运行下面的命令，也可以另开同目录终端。

```powershell
.\.venv\Scripts\python.exe .\get_user_info.py
```

输入 UserId。POST `https://oapi.dingtalk.com/topapi/v2/user/get`，查询参数 `access_token` 由 params 传入，JSON 请求体为 `{"userid":"示例用户ID"}`。成功示例为 `{"errcode":0,"result":{"unionid":"示例UnionId"}}`。即使 HTTP 200，仍需检查 errcode。若没有权限，按官方接口页核对应用的通讯录读取权限和可见范围是否包含本人。

## 3. 在终端创建一条真实待办

[创建钉钉待办任务](https://open.dingtalk.com/document/development/add-dingtalk-to-do-task) · [代码](create_todo.py)

本课使用应用权限 `Todo.Todo.Write` 和路径 `/v1.0/todo/users/{unionId}/tasks`。建议标题用“阅读钉钉待办接口文档”。第三、四课共用的 detailUrl 暂时指向这份官方学习资料。正式应用需换成自己的任务详情页。个人待办接口 `/me/personalTasks` 使用另一项个人权限，本课未接入。

```powershell
.\.venv\Scripts\python.exe .\create_todo.py
```

输入本人的 **UserId** 和标题，例如“实验三 读接口文档”。程序重新查询 UnionId。与第二课的结果核对，输入“确认”才提交。其他输入取消。终端使用手工输入的身份，请只填自己的账号。

| 请求组成 | 本例写法 |
|---|---|
| POST 路径 | `https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks` |
| Query | operatorId 使用本人的 UnionId |
| Header | x-acs-dingtalk-access-token 使用第一课的 Token |
| JSON | subject 是标题，creatorId 是本人，executorIds 是包含本人的数组，sourceId 标识来源 |
| 成功判断 | 响应包含 id，再从钉钉待办中核对 |

权限不足时检查创建待办接口所需的应用权限及发布状态。超时或没有返回 id 时先查钉钉，重复运行脚本会生成新的来源编号。

## 4. 直接私聊创建

启动或保持第二课的新版机器人运行。先发送“帮助”，再发送 **创建待办 实验四 学习工具调用**。命令和标题之间有空格。这条消息直接创建另一条真实待办，没有二次确认。只想创建一条时，可以取消第三课的提交。普通消息继续回复 Hello, world!。当前只处理标题，时间文字也属于标题。

阅读顺序为 process → handle_text → claim_once → create_for_user → get_access_token → get_union_id → create_todo → reply_text → ACK。私聊身份取自回调。processed.sqlite3 保存消息派生编号，防止相同消息重复推送。失败时也保留编号。手动重发属于新消息，先检查原操作结果。本例在回调内等待网络操作，尚未引入后台任务队列。

## 验证记录

前四课已联调。下面的命令不连接钉钉，也不会创建待办。

```powershell
.\.venv\Scripts\python.exe -m unittest -v test_lessons
```

## 5. 切换模型与单轮问答

在现有 .env 中编辑模型段，保留钉钉凭证。参考 [.env.example](.env.example)。每次修改后 Ctrl+C 停止原进程，再启动。切换前后可发“帮助”核对模型。

| MODEL_PROVIDER | 配置 |
|---|---|
| ollama（默认） | OLLAMA_MODEL=qwen3.5:4b，OLLAMA_BASE_URL=http://127.0.0.1:11434 |
| cloud | 填 CLOUD_MODEL_NAME、CLOUD_API_KEY 和 CLOUD_BASE_URL。填服务商提供的 OpenAI Chat Completions 兼容 HTTPS 基础地址，通常以 /v1 结尾，不加 /chat/completions。|

使用 cloud 时“AI 问题”的正文和系统提示词会发送到所选服务商，可能计费。check_model.py 也会使用当前服务并要求模型支持工具调用。两种模式不会自动互相切换。回到本地只需改回 MODEL_PROVIDER=ollama 并重启。

先启动 Ollama。在本目录执行以下命令，分别测试中文和工具参数、自由提问、启动机器人。

```powershell
.\.venv\Scripts\python.exe .\check_model.py
.\.venv\Scripts\python.exe .\course_model.py
.\.venv\Scripts\python.exe .\DingWebServer.py
```

私聊发送 `AI 用两句话解释什么是消息队列`。钉钉负责传输聊天消息。本地首次加载可能较慢，可先运行 check_model.py 预热。当前等待模型生成后回复，长耗时可能导致回调超时。工具测试只检查调用建议。独立指令“创建待办 标题”依然会真实写入。

## 第六课　用 Deep Agent 生成待办草稿

保持 Ollama 运行，在 office_agent 目录另开一个 PowerShell 终端。每条命令独立运行一次，不需要启动钉钉。沿用第五课的 MODEL_PROVIDER，选 cloud 时请求会发送到所选服务商。

```powershell
.\.venv\Scripts\python.exe .\first_agent.py
.\.venv\Scripts\python.exe .\first_agent.py "帮我拟一条待办，复习 Python，预计 1 小时"
.\.venv\Scripts\python.exe .\first_agent.py "整理会议纪要"
```

打开 first_agent.py，按以下顺序读代码。

1. draft_todo 是普通 Python 函数加上 @tool。它按照每段最多 25 分钟向上取整，只返回文字，不写入钉钉。
2. build_agent 复用 course_model()，通过 create_deep_agent 注册工具和系统提示。focus_on_draft 让模型只看到这一个工具。
3. run_agent 先检查输入有没有数字加“分钟”或“小时”。缺少时长时由 Python 提醒，重新运行时带上完整任务。
4. agent.stream 按执行顺序返回状态。AIMessage.tool_calls 是模型提出的调用请求，ToolMessage 是框架执行工具后的结果，最后一条 AIMessage 是模型结合结果写出的回复。

第一条示例应看到 65 分钟分成 3 段。第二条观察模型是否换算成 60 分钟。模型可能省略分段数，核对“工具返回”一行。只有最终回答而没有工具返回时，不能认定工具已执行。

每次运行后退出，草稿不会保存。现有机器人仍使用第五课的 AI 指令。可运行 ` .\.venv\Scripts\python.exe -m unittest -q ` 离线测试。

## 第七课　从钉钉私聊调用 Deep Agent

如果旧机器人还在运行，在原终端按 Ctrl+C 停止一次。保持 Ollama 运行，在 office_agent 目录执行以下命令。

```powershell
.\.venv\Scripts\python.exe .\DingWebServer.py
```

看到 v0.7.0 后，私聊机器人发送“帮助”，检查回复中有 Agent。只需要运行这个入口。

| 私聊输入 | 行为 |
|---|---|
| Agent 帮我安排学习 Redis 消息队列，预计 65 分钟 | 模型提取一条任务，机器人展示标题、分钟数和分段数。使用数字加分钟或小时 |
| 取消 | 丢弃草稿，不写入 |
| 确认创建 | 使用当前私聊本人的身份提交，收到钉钉任务 ID 后再报告成功 |
| AI 问题 | 仅问答 |
| 创建待办 标题 | 旧指令，直接写入，不经过 Agent 确认 |

每次只处理一条待办。请先核对标题和分钟数，若不正确，先取消再重新发完整请求。确认窗口为 10 分钟，过期在下次处理指令时清理。重启会丢弃内存中的待确认草稿。重复消息编号保存在 processed.sqlite3。网络超时或未收到 ID 时先在“待办 → 待我处理”搜索标题，避免重复提交。

### 对照代码阅读

1. DingWebServer.handle_text 校验私聊身份、消息编号并分流。Agent 和 AI 都使用 course_model.py 选定的模型，切换 cloud 会把问题发给所选服务商。
2. first_agent.build_agent 接收工具和检查点存储。第六课的独立终端演示仍只生成草稿。
3. ding_agent.TodoRun.start 注册 create_dingtalk_todo 工具。模型给出 title 和 minutes，工具调用 draft_todo 计算分段。LangGraph 的 interrupt 暂停执行，InMemorySaver 保存本次状态。
4. 同一组织、私聊和用户发送“确认创建”后，TodoRun.confirm 使用 Command 恢复执行。工具从开头重跑，在中断点之后校验原草稿并调用 create_for_user。标题附带预计分钟数，不设置截止时间或提醒。分段数仅供参考。
5. create_todo.py 沿用第三课的[创建钉钉待办任务接口](https://open.dingtalk.com/document/development/add-dingtalk-to-do-task)，使用应用凭证、本人 UnionId 和原始消息对应的 sourceId。此为应用待办，“去查看”沿用第三课的文档链接。若需要自有详情页，后续替换 LESSON_URL。

运行 ` .\.venv\Scripts\python.exe -m unittest -q ` 可离线验证，不会创建真实待办。

## 第八课　多轮对话与短期记忆

原终端按 Ctrl+C，切到 office_agent，执行 `.\.venv\Scripts\python.exe .\DingWebServer.py`。看到 v0.8.0 后，在同一私聊中逐条发送，每次等回复再继续。

| 输入 | 观察结果 |
|---|---|
| AI 清空记忆 | 清空当前会话的 AI 问答 |
| AI 项目代号是青竹47，请只回复收到 | 日志显示携带 0 轮历史 |
| AI 刚才的项目代号是什么 | 日志显示携带 1 轮历史，答案应包含青竹47 |
| AI 查看记忆 | 显示 2 轮。查看和清空都不调用模型 |
| AI 清空记忆 | 再查看应为 0 轮。不会删除钉钉客户端聊天记录 |
| Agent 学习 Redis 消息队列 | 暂存任务，等待补充数字时长 |
| 65 分钟 | 展示草稿。补充时长也可使用 Agent 65 分钟 |
| 取消 | 丢弃任务。只有回复“确认创建”才会提交这份草稿 |

### 从入口跟踪第二次追问

1. DingWebServer.handle_text 从回调组合出组织、会话和发送人三个字段，定位当前私聊。
2. chat_memory.chat 读取最近成功的完整问答。Session.history 把每轮还原为 human 和 ai 两条消息。忙时请等待，失败的回答不加入历史。
3. course_model.chat_message 按系统提示、历史消息、新问题的顺序调用模型。当前提供商会收到这些内容。切换到云端时也会发送近期上下文。
4. 回答成功后写入内存队列。最多 5 轮、共 1800 个字符，超出时丢弃最早的整轮。单轮超长会提示重置。距上次成功问答 30 分钟后失效，下次处理 AI 指令时清理。重启丢失，不写入 SQLite。
5. ding_agent.handle_agent 独立保存待补充的任务 10 分钟，补齐时长后才启动 Deep Agent。第七课的确认和取消仍然有效。AI 清空记忆不影响待办，取消也不删除 AI 问答。

离线测试命令为 `.\.venv\Scripts\python.exe -m unittest -q`。
