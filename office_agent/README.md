# 钉钉办公助手 v1.0.0

[**项目全流程手册** · 十六课路线、Python 文件索引、数据传递与存储、只读 SQL 实验](docs/00-office-agent-guide.md)

[第十三至十六课 · 多智能体工作流、断点恢复、钉钉联调和重启说明](docs/13-16-workflow.md)

私聊试发「分步任务 帮我设计三天的 Redis 实验，每天一小时」。发送「任务状态」，核对计划后按提示继续。

[前四课接口手册与排错记录](docs/01-04-dingtalk.md)

在 PowerShell 进入 `C:\Users\33633\Desktop\model\office_agent`。下面都使用本目录的解释器，不需要激活脚本。凭证来自同目录的 `.env`。若已在后台重置密钥，更新 DINGDING_SECRET 后重启机器人。禁止分享凭证、完整日志或带查询参数的请求 URL。

## 第十二课 · Redis 消息队列

[运行步骤、队列原理、观察命令和故障实验](docs/12-redis.md)

私聊发「后台任务 用三句话介绍 Redis」，收到编号后发「任务结果」查最新一条。
后台任务只生成文本，不创建钉钉待办。普通私聊和原有 Agent 指令仍走原有流程。

## 第十一课 · 智能长期记忆

在钉钉私聊中逐条发送，每次等回复再继续。用 DB Browser 打开本目录的
###PLACEHOLDER###
选择“浏览数据”中的 memories 表，刷新观察。

| 输入 | 观察 |
| --- | --- |
| 我叫田周，项目代号是星河88，我喜欢用Python开发。 | 模型提取资料，预览只显示新增或变化项。此时 memories 保持原样 |
| 确认保存 | 在原私聊中一次写入全部预览项。没有变化时无需确认 |
| 我的项目代号改成青竹47 | 核对预览中旧值和新值 |
| 取消保存 | 放弃整批变更 |
| 我的项目代号是什么？ | 从数据库读取当前值 |

也可以使用“保存资料 以后叫我小田”显式触发提取。“AI 问题”强制问答。
旧指令“记住 键 值”仍直接保存。“取消”和“确认创建”只处理待办。
每个私聊同一时间只保留一份预览，10 分钟有效，进程重启后失效。预览不写入聊天历史表，
去重表仍记录消息编号。预览有误请取消并用短句重发。已保存资料明文保存在本机。

1. [intent.py](intent.py) 用常见自述句式筛选输入，普通聊天不自动提取。
2. [smart_memory.py](smart_memory.py) 仅把本次资料发给配置的模型，解析 JSON，校验字段和原文。
   可提取姓名、称呼、项目名称、项目代号、编程语言偏好、回复偏好、学习方向、职业。
   模型可能漏项或误判。云端模式会发给所选服务商，敏感词过滤有限，请勿输入秘密。
3. [DingWebServer.py](DingWebServer.py) 校验私聊、身份与消息编号。确认后
   [storage.py](storage.py) 的 save_facts 在同一事务里核对旧值并写入。任一待更新值已变化就放弃整批。
4. 在项目目录运行 `.\.venv\Scripts\python.exe -m unittest test_smart_memory -v`。测试仅使用临时库和模拟模型。

## 第十课怎么试

在钉钉私聊中逐条发送，等回复后再发下一句。

| 输入 | 观察 |
| --- | --- |
| 我的项目代号是什么？ | lookup 按本人记忆键查询，命中时原样返回，未命中转问答 |
| 请用我的项目代号写一句项目简介 | chat 结合最近 10 项长期记忆和短期对话调用模型 |
| 再短一点 | 延续上轮模型问答 |
| 怎么创建待办？ | 只回答，不提交 |
| 帮我安排学习 Redis | draft 等待补充时长 |
| 65 分钟 | 生成草稿，检查标题和时间 |
| 取消 | 放弃草稿。若确实要写入，改发「确认创建」 |

[意图规则](intent.py) → [私聊分流](DingWebServer.py) → [问答](chat_memory.py) 或 [任务](ding_agent.py)。
规则只覆盖常见说法。普通私聊默认发给当前模型，切换云端前请注意资料范围。精确查库不计入短期问答。
如需强制问答可以用「AI 问题」，强制拟稿用「Agent 任务」。保存、删除记忆仍使用「记住 键 值」「忘记 键」。
**第四课的「创建待办 标题」快捷指令会直接写入钉钉。** 测试草稿时用「帮我安排…」。
聊天里的“明天”不保证设置截止日期，目前草稿只处理标题和预计时长。重启前处理好待确认的草稿。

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

启动或保持第二课的新版机器人运行。先发送“帮助”，再发送 **创建待办 实验四 学习工具调用**。命令和标题之间有空格。这条消息直接创建另一条真实待办，没有二次确认。只想创建一条时，可以取消第三课的提交。普通私聊从第十课开始默认进入问答。当前只处理标题，时间文字也属于标题。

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

## 第九课　通过钉钉观察 SQLite 的变化

业务库在 data/office_agent.sqlite3。使用 DB Browser for SQLite 的“浏览数据”页，选择表后点击刷新。程序运行时建议只读打开。首次启动会从 processed.sqlite3 复制旧 seen 表的去重编号，保留原库。历史钉钉消息和待办不会自动导入。

| 按顺序私聊发送 | 观察结果 |
|---|---|
| 数据库演示 | Python 新增、查询、更新、删除一条随机命名的练习记忆，返回每次 SELECT 的实际值 |
| 数据库状态 | users 和 conversations 保存本人、会话。显示当前会话各表统计 |
| 记住 课程代号 青竹47 | memories 多一行。相同名称再次写入会更新原值 |
| 查看长期记忆 | 列出本人最近 10 项 |
| 记住 课程代号 星河88 | 刷新 memories，观察同一行的 memory_value 更新 |
| AI 我的课程代号是什么 | AI 使用最近 10 项记忆。messages 新增一轮 user 和 assistant 消息 |
| Agent 整理{课程代号}的会议纪要，预计 45 分钟 | 按名称查询本人的记忆后传给模型。检查草稿，tasks 状态为 DRAFT |
| 取消 | tasks 状态变成 CANCELLED，不会写钉钉待办。确认创建会真实写入 |
| 忘记 课程代号 | 删除该条长期记忆。已生成的问答和任务仍可包含旧值 |
| AI 清空记忆 | 删除本会话 messages 记录，不影响长期记忆和任务 |

processed_messages 记录业务指令的去重编号。AI 问答在保留窗口内按消息编号去重。最近问答最多 5 轮、合计 1800 字符，闲置 30 分钟后下次读取清理。长期记忆跨重启保留，使用本地明文 SQLite，勿保存口令、令牌等敏感信息。切换 cloud 会将近期问答和相关记忆发送到选定服务商。任务表记录输入、草稿、状态和回执，重启后未确认任务标为 INTERRUPTED，提交中断标为 UNKNOWN，请核对钉钉，不会自动重复提交。

### 本地分步实验

在 office_agent 目录运行以下命令。第二条使用独立的 demo.sqlite3。每次回车前，在可视化工具中刷新该练习库的 memories 表，依次看到青竹47、星河88和空表。

```powershell
.\.venv\Scripts\python.exe .\storage.py
.\.venv\Scripts\python.exe .\demo_db.py
```

阅读顺序为 schema.sql → storage.py → DingWebServer.py 的 memory_command → chat_memory.py → ding_agent.py。手动启动时先确认没有后台实例，再运行 `.\.venv\Scripts\python.exe .\DingWebServer.py`。
