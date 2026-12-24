# 钉钉智能办公助手｜从一条私聊到一份可恢复的办公文稿

**v1.0.0 · 第 1—16 课 · 项目全流程手册（第一版）**

读完这份手册，你可以沿着一条消息找到处理它的 Python 函数、传递的参数、写入的数据表，以及程序重启后继续执行的位置。文件链接均从本手册所在的 `docs` 目录出发，可在 VS Code 中打开源码。

[先看全景](#overview) · [十六课路线](#lessons) · [跟踪一条任务](#walk) · [其他消息怎么走](#routes) · [存储和恢复](#data) · [26 个 Python 文件](#files) · [动手验证](#lab)

<a id="overview"></a>
## 1. 先看全景

如果只记住一句话，就记住 **机器人负责接收和回复，Worker 负责后台执行，SQLite 保存业务记录与工作流断点，Redis 负责传递任务编号和广播进度**。

例如，你发出「分步任务 为{项目名称}设计三天的 Redis 实验」后，第一次收到的回复是任务编号。此时文稿可能还没有开始生成。你用这个编号查询进度、继续任务，最后取回成稿。想把它加入真实的钉钉待办，还要走一次单独的待办确认流程。

```mermaid
flowchart TD
    U[钉钉私聊] -->|Stream 文本回调| B[DingWebServer.py]
    B --> I[intent.py 识别意图]
    I -->|普通问答| C[chat_memory.py]
    I -->|记忆预览与确认| M[smart_memory.py]
    I -->|拟待办| A[ding_agent.py]
    I -->|后台请求| Q[task_queue.py]
    C <--> S[(业务 SQLite)]
    M <--> S
    A -->|本人确认| D[create_todo.py]
    I -->|创建待办 快捷指令| D
    D --> API[钉钉服务端 API]
    Q -->|正文和状态| S
    Q -->|仅任务编号| R[(Redis Streams)]
    R --> W[queue_worker.py]
    W -->|后台任务| L[course_model.py]
    W -->|办公 / 分步 / 通知| G[office_flow.py]
    G <--> K[(LangGraph 断点库)]
    G --> L
    C --> L
    M --> L
    A --> L
    W -->|阶段和结果| S
    W -->|编号和进度| P[Redis Pub/Sub]
    S -->|按本人会话查询| B
    B -->|回复| U
```

**三个容易混淆的入口**

| 想做什么 | 从哪里开始 | 是否需要 Worker |
|---|---|---|
| 直接问问题、查询记忆、拟一条待办 | 钉钉 → `DingWebServer.py` | 否。涉及模型推理时仍需模型服务 |
| 交给后台生成内容 | 钉钉 → `task_queue.py` → Redis → `queue_worker.py` | 是。普通后台任务调用一次模型，办公任务运行工作流 |
| 单独学习某个接口 | 在终端运行对应的教学脚本 | 否。脚本会按自身逻辑调用真实服务或使用练习库 |

钉钉 **Stream** 是钉钉把用户消息推送给机器人的通道。Redis **Streams** 是机器人和 Worker 之间的任务队列。Redis **Pub/Sub** 是进度广播，只有在线订阅者能收到。三者名字相近，排错时先确认消息停在哪一段。

<a id="lessons"></a>
## 2. 从第一课到第十六课

课程按学习顺序排列。运行时程序会根据意图选择分支，一条消息只经过其中一部分。

| 课次 | 要解决的问题 | 核心模块和可观察结果 |
|---|---|---|
| 01 应用鉴权 | Python 怎么以应用身份访问钉钉？ | `get_access_token.py` 读取本地凭证，取得 AccessToken 和有效期。终端只显示有效期 |
| 02 用户身份 | 怎么知道待办要交给谁？ | 私聊「我的ID」取回调中的 UserId，`get_user_info.py` 查询该成员的 UnionId |
| 03 待办接口 | 怎么创建一条真实待办？ | `create_todo.py` 组织请求，成功后取回钉钉待办 ID |
| 04 聊天机器人 | 怎样把接口接入私聊？ | `DingWebServer.py` 注册回调、读取消息、校验身份、调用接口并回复 |
| 05 大模型 | 本地和云端怎么切换？ | `course_model.py` 统一调用方式，`check_model.py` 测试问答和工具参数 |
| 06 第一个 Deep Agent | 怎样让模型选择并调用工具？ | `first_agent.py` 注册 `draft_todo`，把总时长拆成最多 25 分钟一段的计划 |
| 07 真实工具与确认 | 模型提出操作后，谁来批准？ | `ding_agent.py` 在工具写入前暂停，收到「确认创建」后恢复并调用钉钉 |
| 08 多轮对话 | 如何理解「再短一点」？ | `chat_memory.py` 把最近的问答按顺序发给模型，限制轮数、字符数和闲置时间 |
| 09 SQLite 持久化 | 机器人重启后还能读到什么？ | `schema.sql`、`storage.py` 建立最初六张表，`demo_db.py` 演示增删改查 |
| 10 意图识别 | 不加 AI 前缀也能提问吗？ | `intent.py` 先匹配明确指令和常见句式，未匹配时进入普通问答 |
| 11 智能长期记忆 | 怎样从一段话提取多条资料？ | `smart_memory.py` 请求 JSON、核对原文、展示新旧值，确认后整批保存 |
| 12 Redis 消息队列 | 如何先回任务编号，之后再执行？ | `task_queue.py` 写业务库并投递，`queue_worker.py` 取消息，结果落库后确认消费 |
| 13 异步任务管理 | 如何看进度、取消、接收提醒？ | `任务状态` 查业务库，Worker 广播阶段，`通知任务` 由机器人在原私聊尝试提醒 |
| 14 LangGraph | 多个步骤如何衔接和恢复？ | `office_flow.py` 定义状态图、分支、汇总、条件边和持久化检查点 |
| 15 子 Agent | 谁分析、谁写、谁审？ | 主助手规划与修订，四个专业助手分别分析、评估风险、撰稿和审校 |
| 16 业务集成 | 怎样从记忆走到实际办公动作？ | `{项目名称}` → 工作流 → 成稿 → `转待办` → 本人核对草稿并决定是否创建 |

<a id="walk"></a>
## 3. 跟踪一条任务，看看数据怎样在模块之间传递

下面是一组教学示例，所有编号与资料均为示意。假设当前用户已经保存了「项目名称 = 青竹办公助手」。示例里把同一个任务编号写成 `q-0123456789abcdef`，实际操作请复制自己收到的完整编号。

### 3.1 钉钉把什么发给 Python？

```text
分步任务 为{项目名称}设计三天的 Redis 实验，每天 60 分钟，并给出验收标准。
```

[消息入口](../DingWebServer.py) 的 `build_client()` 注册文本回调。`EchoTextHandler.process()` 跳过非文本消息，为本次处理生成短日志编号 `trace`，通过 `asyncio.to_thread` 调用同步函数 `handle_text()`。下面只列该分支需要的回调字段。

```json
{
  "msgtype": "text",
  "msgId": "msg-demo-01",
  "conversationType": "1",
  "senderCorpId": "org-demo",
  "chatbotCorpId": "org-demo",
  "conversationId": "room-demo",
  "senderStaffId": "user-demo",
  "text": {"content": "分步任务 为{项目名称}设计三天的 Redis 实验，每天 60 分钟，并给出验收标准。"}
}
```

1. `classify(text)` 识别出 `Intent("queue", 原始文本)`。这里的 `queue` 也包括查询和控制命令，实际动作由 `queue_command()` 再细分。
2. `handle_text()` 检查单聊、员工身份以及回调提供的组织标识。帮助信息在这一步之前即可返回。接收人来自回调，正文里的名字不能代替身份。
3. `Store(DB, (组织ID, 会话ID, 员工ID), 昵称)` 查找或创建本地用户和会话，得到 `store.uid` 与 `store.cid`。设两者分别为 7 和 12。
4. `queue_command()` 拆出模式「分步任务」和正文。`submit()` 按 `user_pk=7` 查找「项目名称」，找不到就提示并停止；找到后将其替换为原值。提交后再修改记忆，不会自动改写这份任务正文。

### 3.2 正文、编号和状态分别去哪儿？

[生产者](../task_queue.py) 根据本地会话编号和钉钉 `msgId` 计算稳定的 `q-` 编号。重复推送同一条消息时，数据库主键防止重复建任务。手动再发一遍相同的文字通常会产生新的 `msgId`。

| 位置 | 此时保存或传递的内容 |
|---|---|
| `tasks` | `task_id=q-0123456789abcdef`、`conversation_pk=12`、`input_text=为青竹办公助手设计……`、`status=OUTBOX` |
| `workflow_jobs` | 同一 `task_id`、`mode=分步任务`、`stage=等待规划`、`approved=0` |
| Redis `office:jobs` | `{"id":"q-0123456789abcdef"}`。Stream 自己还会分配一个消息条目 ID |
| 钉钉第一次回复 | 任务编号与查询方法。此时不能据此判断文稿已经完成 |

两张业务表在同一次 SQLite 事务内写入。之后 `dispatch()` 执行 `XADD`，成功后把仍处于 `OUTBOX` 的记录改成 `QUEUED`。Redis 暂时不可用时，正文仍在本地，Worker 会检查待投递记录。**此时不要重复发送原文。**

### 3.3 Worker 如何领取和执行？

[消费者](../queue_worker.py) 的 `prepare()` 创建或连接消费组 `writers`，恢复遗漏的未完成任务。`step()` 先检查固定消费者 `local` 尚未确认的消息，再用 `>` 读取新消息。`consume()` 按任务编号取回正文，更新为 `RUNNING`，释放写事务后再调用模型。

| 私聊入口 | Worker 实际执行 | 记忆与结果 |
|---|---|---|
| `后台任务 内容` | `course_model.ask()` 生成一次文本 | 不自动附加对话历史或展开记忆占位符。结果写入 `tasks.preview` |
| `办公任务 内容` | 自动执行多助手工作流 | 展开明确引用的记忆，保存最终稿和过程摘要 |
| `分步任务 内容` | 完成计划后暂停，收到继续指令再执行 | 暂停时 `preview` 是计划，完成后变成最终稿 |
| `通知任务 内容` | 自动执行多助手工作流 | 机器人在原消息首次回复成功后开始检查，完成或失败时尝试提醒一次 |

通知由机器人进程每 3 秒检查一次业务库，最多 300 次。Redis 广播用于在线观察。若机器人重启、回调过期或约 15 分钟内未完成，可直接用 `任务结果 编号` 领取。回调地址不写入任务库。

### 3.4 多个 Agent 拿到的是同一份资料吗？

[工作流](../office_flow.py) 的 `OfficeState` 是共享状态，`INPUTS` 决定每个角色实际收到哪些字段。`delegate()` 为每次委派创建独立的模型消息上下文。主助手使用 `create_deep_agent`，四个专业助手使用 `create_agent`。它们可以使用同一个 Qwen 模型，角色和输入各不相同。

```mermaid
flowchart TD
    P[主助手 plan] --> T{分步任务尚未放行}
    T -->|是| H[PAUSED 等待继续]
    H -->|继续任务| F[分派]
    T -->|否| F
    F --> A[分析员 analysis]
    F --> R[风险专员 risks]
    A --> W[两份结果齐备后撰稿 draft]
    R --> W
    W --> V[审校 review]
    V -->|通过| D[保存初稿]
    V -->|有修改意见| X[主助手修订一次 revision]
    X --> Z[保存修订稿]
```

| 节点 | 实际输入字段 | 写回字段及作用 |
|---|---|---|
| 主助手规划 | `request` | `plan`，列出提纲和验收标准 |
| 分析员 | `request, plan` | `analysis`，列出关键内容和行动建议 |
| 风险专员 | `request, plan` | `risks`，指出约束和缺失信息 |
| 撰稿人 | `request, plan, analysis, risks` | `draft`，汇总两份意见形成初稿 |
| 审校员 | `request, draft` | `review`，判断是否满足最初要求 |
| 主助手修订 | `request, draft, review` | `revision`，有修改意见时生成一次修订稿 |

图允许两个分析分支并行，底层模型可能串行推理。`workflow_jobs.stage` 仅显示最近启动的一个节点。`任务过程` 展示计划、分析、风险、审校四项中已有的摘要，每项最多 400 字。`任务结果` 展示文稿。图内节点只生成文本，不会自行联网查资料或操作钉钉。

### 3.5 暂停后为什么还能继续？

```text
任务状态 q-0123456789abcdef
继续任务 q-0123456789abcdef
任务过程 q-0123456789abcdef
任务结果 q-0123456789abcdef
```

- **首次暂停**。`run_flow()` 在 `plan` 完成后暂停，`SqliteSaver` 把图状态写入断点库。Worker 把计划写入业务库，标记 `PAUSED`，随后确认并删除本次 Redis 条目。等待用户期间不占用 Worker。
- **用户继续**。`control()` 核对会话和状态，放行暂停的计划，设置 `approved=1` 并将同一任务重新投递。`thread_id` 仍等于原任务编号。`get_state()` 找到待执行节点，`invoke(None, ...)` 从断点继续。
- **执行完成**。审校通过时保存初稿，否则修订一次。Worker 将最终稿写入 `tasks.preview`，将工作摘要写入 `workflow_jobs.notes`，状态更新为 `DONE`。回复「任务结果」时读取这份已保存文稿，无需再请求模型。
- **转为真实待办**。发送 `转待办 q-0123456789abcdef 60分钟`。`todo_request()` 只读取当前会话已完成的工作流，清理首行并截取最多 48 字作标题，再生成一条跟进草稿。它不会自动拆成三天的多条待办。只观察演示就回复 `取消`。

<a id="routes"></a>
## 4. 同一个聊天框里，其他消息走哪条路？

### 4.1 精确查询、普通问答、连续追问

| 发给机器人 | 分支与数据变化 |
|---|---|
| `我的项目代号是什么？` | `lookup` → `Store.lookup("项目代号")`。命中直接返回原值，不写问答历史。未命中时用原问题走模型问答 |
| `请用我的项目代号写一份项目介绍` | `chat` → 恢复最近问答 → 加入本人最近 10 项长期资料 → `ask()` → 保存成功的一问一答 |
| `再短一点` | 同一会话读取上一轮问题和成稿，继续调用模型 |
| `AI 查看记忆` | 查看短期问答轮数。`查看长期记忆` 列出的是当前用户的资料键值 |
| `AI 清空记忆` | 清除当前会话的短期问答，长期资料、钉钉聊天记录和后台任务仍保留 |

`chat_memory.chat()` 维护内存中的会话对象，并在可用时从 `messages` 恢复历史。每轮用相同的 `turn_id` 保存一条 `user` 和一条 `assistant`。最多保留 5 轮，问答文本合计最多 1800 字符，超长单轮会重置窗口。距最近成功问答闲置 30 分钟后，下次读取时清理。**数据库里的 messages 并不是钉钉聊天记录的完整副本。**

### 4.2 长期记忆的两种写法

| 输入 | 保存时机 | 适合场景 |
|---|---|---|
| `记住 项目代号 星河88` | 明确键和值，直接写入或更新 `memories` | 需要精确保存编号或自定义字段 |
| `保存资料 我叫小田，喜欢用Python开发` | 提取候选值、展示预览，收到 `确认保存` 才写入 | 一句话提供多条资料 |
| `忘记 项目代号` | 直接删除本人对应的记忆行 | 停止后续精确读取。历史问答和已展开的任务快照不会联动删除 |

自然语言自述也可能触发提取。`smart_memory.extract()` 只向模型传递这次提供的资料，要求返回 JSON，例如 `{"姓名":"小田","编程语言偏好":"Python"}`。允许的字段包括姓名、称呼、项目名称、项目代号、编程语言偏好、回复偏好、学习方向和职业。

`original()` 核对候选值能否在原文中定位；`manage()` 与已有值比较，只预览变化项。预览按会话暂存在机器人内存中，10 分钟内有效，重启后失效。`确认保存` 时 `Store.save_facts()` 开启写事务，先核对旧值，任一待写字段已经变化则整批放弃。`取消保存` 只丢弃预览。即使尚未确认，用户、会话和去重记录也可能已经存在。

### 4.3 钉钉待办从哪里创建？

> **真实写入提醒**　`创建待办 写报告` 是保留的快捷命令，匹配后会直接请求钉钉。练习时建议用 `帮我安排写报告，预计 60 分钟`，查看草稿后回复 `取消`。

- **先预览再创建**。`ding_agent.handle_agent()` 缺少时长时等待补充，例如单独回复 `60分钟`。`TodoRun.start()` 调用 Deep Agent，工具生成草稿，`interrupt()` 暂停。只有同一会话回复 `确认创建` 并通过草稿核对，才会执行创建。该流程使用内存型 `InMemorySaver`，不同于后台办公任务的磁盘断点。
- **直接创建**。快捷命令绕过草稿，直接调用 `create_for_user()`。独立运行 `create_todo.py` 则需要在终端输入「确认」。三种入口最终都使用相同的钉钉 API 调用链。

| 顺序 | 请求与关键参数 | 数据交给谁 |
|---|---|---|
| 1 | `POST https://api.dingtalk.com/v1.0/oauth2/accessToken`，JSON 传 `appKey` 和 `appSecret` | 返回 `accessToken` 和 `expireIn`，凭证供本次调用使用 |
| 2 | `POST https://oapi.dingtalk.com/topapi/v2/user/get`，查询串传 `access_token`，JSON 传 `userid` | 读 `result.unionid`，用于下一次请求 |
| 3 | `POST https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks`，查询参数 `operatorId`，请求头 `x-acs-dingtalk-access-token` | 请求体给出 `sourceId、subject、creatorId、executorIds、detailUrl`，返回的 `id` 是远端待办 ID |

当前脚本创建应用待办，创建人与执行人均指向本人；详情链接指向学习资料。预计时长会写入草稿路径生成的标题，不能据此推断设置了截止时间。收到 `UNKNOWN` 时先去钉钉核对，避免重复创建。接口细节见[前四课手册](01-04-dingtalk.md)和[凭证说明](01-token.md)。

<a id="data"></a>
## 5. 数据到底保存在哪里？

### 5.1 先分清几个编号

| 编号 | 来源与用途 |
|---|---|
| `senderStaffId` / UserId | 钉钉组织内成员身份，来自回调。`我的ID` 返回它 |
| `unionid` | 通过通讯录接口取得，作为当前待办接口的用户标识 |
| `users.id` / `conversations.id` | SQLite 自增的本地行号。代码里对应 `store.uid` 和 `store.cid` |
| `msgId` / `trace` | 前者来自钉钉，用来识别同一条推送；后者是程序为一次回调生成的短日志编号 |
| `source_id` / `sourceId` | 本地业务去重标识及待办请求的来源编号。原待办草稿恢复时沿用该任务的来源编号 |
| `q-…` | 后台任务的 `tasks.task_id`，同时关联 `workflow_jobs.task_id` 和 LangGraph `thread_id` |
| Redis 条目 ID | `XADD` 产生，供 `XACK` 和 `XDEL` 定位本次投递。继续同一个任务可产生新的条目 ID |
| `external_task_id` | 钉钉创建成功后返回的远端待办 ID。文稿的 q- 编号不能直接作为钉钉待办 ID |

### 5.2 业务数据库的七张表

打开 `data/office_agent.sqlite3`。第九课创建六张表，集成多助手工作流时增加了第七张 `workflow_jobs`。真实字段定义见 [schema.sql](../schema.sql)。

```mermaid
erDiagram
    users ||--o{ conversations : user_pk
    users ||--o{ memories : user_pk
    conversations ||--o{ messages : conversation_pk
    conversations ||--o{ tasks : conversation_pk
    conversations o|--o{ processed_messages : conversation_pk
    tasks ||--o| workflow_jobs : task_id
```

| 表 | 什么时候写入 | 主要字段及读取用途 |
|---|---|---|
| `users` | 通过身份检查、构造 Store 时创建或更新 | `corp_id + user_id` 唯一标识组织内用户，另存昵称和最近活动时间 |
| `conversations` | 首次进入会话时创建，后续更新活动时间 | `user_pk + conversation_id` 定位当前会话 |
| `messages` | 模型问答成功并在长度限制内时成对写入 | `conversation_pk、turn_id、role、content` 用于短期追问 |
| `memories` | 手动记录或确认智能预览时写入 | `user_pk + memory_key` 唯一，`memory_value` 为最新值。按用户读取，可跨本人会话 |
| `tasks` | 拟待办、直接创建、提交后台请求时写入，随后更新状态 | `input_text` 原始或展开后的任务，`preview` 存草稿、计划、结果或失败说明，`external_task_id` 存远端回执 |
| `processed_messages` | 处理需要防重的指令时登记 | `source_id` 主键。旧库迁入的去重号可能没有 `conversation_pk`。记录存在只表示已接收，不代表执行成功 |
| `workflow_jobs` | 提交办公、分步或通知任务时与 tasks 同事务新增 | `mode、stage、notes、approved` 记录模式、最近阶段、过程摘要和计划放行标记。普通后台任务没有这行 |

同一个人的两个会话可以读取同一份长期资料，但问答历史、任务查询和工作流控制按会话隔离。指标也要分开看，`数据库状态` 中的消息数量只统计保留的问答消息。

### 5.3 其他数据位置和生命周期

| 位置 | 内容 | 重启后如何处理 |
|---|---|---|
| `data/office_agent.graph.sqlite3` | LangGraph 图状态与检查点，第一次执行正式工作流时创建 | Worker 通过同一 `thread_id` 读取。不要手改序列化字段 |
| Redis `office:jobs` | 未清理的任务投递，消费组 `writers` | Redis 使用 AOF 和 Docker 命名卷；Worker 启动或重连还会核对本地未完成任务 |
| Redis `office:progress` / `office:worker` | 在线广播 / 约 210 秒有效的心跳 | 广播不回放；心跳只能说明近期活动，无法保证模型可用 |
| 机器人进程内存 | 待办待补充信息、草稿、记忆预览、通知监听及短期缓存 | 草稿、预览和提醒监听随进程退出消失；有效期内的问答可从业务库恢复 |
| `data/demo.sqlite3` / `processed.sqlite3` | 教学脚本练习库 / 旧版去重库 | 前者由 `demo_db.py` 使用，后者用于首次迁移。核对正式记忆要打开业务库 |
| `.env` / 运行日志 | 本机应用与模型配置 / PID、追踪号、阶段和耗时 | 配置变更后重启机器人和 Worker。终端直接启动默认输出到终端；重定向启动时才有对应日志文件 |

**隐私提示**　业务库、断点库和备份可能包含原文。切换云端时，普通聊天会发送近期问答和相关长期资料；后台工作流发送任务正文、已引用的记忆和相应节点产物。请勿在消息中粘贴密码、令牌或应用密钥。不要分享 `.env`、真实数据库或完整回调链接。

### 5.4 从状态反推下一步

| 看到的状态 | 当前含义和建议操作 |
|---|---|
| `OUTBOX → QUEUED → RUNNING` | 先写业务库，再投递，再执行。短任务可能很快越过中间状态 |
| `PAUSED` | 计划已保存，发送 `继续任务 完整编号` 或 `取消任务 完整编号` |
| `DONE` / `FAILED` | 成功时查结果。多助手任务失败时修复服务后可用原编号继续；普通后台任务失败后需重新提交 |
| `CANCELLED` | 已取消，不能再用该编号继续。需要时重新提交 |
| `WAITING → GENERATING → DRAFT` | 待办草稿在等时长、生成中或等确认。`取消` 放弃草稿，超时清理后为 `EXPIRED` |
| `SUBMITTING → COMPLETED` | 待办正在提交或已取得远端回执。注意文稿成功叫 `DONE`，真实待办创建成功叫 `COMPLETED` |
| `INTERRUPTED` / `UNKNOWN` | 机器人重启使旧待办草稿中断，需重新拟稿；若远端提交结果不明，先核对钉钉 |

**两个恢复层次**　Worker 在写入处理结果后执行 `XACK` 和 `XDEL`。若进程在此之前退出，Redis 能重新交付消息；LangGraph 再决定从哪个已提交步骤继续。尚未完成的模型调用可能重跑，已完成的终态任务在重复投递时会跳过。不能把这个机制直接套到付款、发信或重复创建待办等外部写操作上。

<a id="files"></a>
## 6. Python 文件逐个查阅

以下覆盖 `office_agent` 自有的 26 个 Python 文件，不含虚拟环境和缓存。正常运行只需要启动两个 Python 入口。其他文件由它们导入，或者用于单独学习和测试。

### 6.1 运行与演示文件（17 个）

| 文件 | 先看哪个函数 | 输入、作用与去向 |
|---|---|---|
| [DingWebServer.py](../DingWebServer.py) | `main → build_client → process → handle_text` | 常驻入口一。初始化业务库、接收回调、分流、返回钉钉；`notify_once` 监听指定通知任务 |
| [bot_runtime.py](../bot_runtime.py) | `single_instance、configure_logging` | 分别保护机器人和 Worker 单实例，日志附加 PID，过滤第三方 SDK 的敏感日志 |
| [intent.py](../intent.py) | `classify、is_duration` | 将私聊文本解析为 `Intent(kind, value)`。规则识别问答、资料、时长、确认与队列命令 |
| [get_access_token.py](../get_access_token.py) | `credentials、post_json、get_access_token` | 读取应用凭证，统一处理 HTTP、JSON 和业务错误，输出令牌和有效期 |
| [get_user_info.py](../get_user_info.py) | `get_union_id` | 输入成员 UserId 和应用令牌，返回接口需要的 UnionId |
| [create_todo.py](../create_todo.py) | `create_for_user、create_todo` | 串联前三课真实请求，输入本人 ID、标题、来源号，输出钉钉待办 ID |
| [course_model.py](../course_model.py) | `course_model、chat_message、ask` | 按配置构造并缓存模型，支持普通文本与工具调用。`ask` 提供文本给聊天或普通后台任务 |
| [check_model.py](../check_model.py) | 文件末尾主程序 | 终端独立检查一次问答和一次工具参数提取，不写入真实待办 |
| [first_agent.py](../first_agent.py) | `draft_todo、build_agent、run_agent` | 构建 Deep Agent，演示工具调用和分段计时。单独运行只拟稿；钉钉模式注入带确认的工具 |
| [ding_agent.py](../ding_agent.py) | `handle_agent、TodoRun.start、confirm` | 管理每个会话的待补充任务和待办草稿，核对批准和预览内容后调用真实 API |
| [chat_memory.py](../chat_memory.py) | `chat、Session.history` | 装配历史和资料，调用问答模型，处理会话忙碌、重复消息和清空，成功后回写短期历史 |
| [storage.py](../storage.py) | `initialize、connect、Store` | 封装 SQLite 连接、初始化、旧去重迁移、用户会话定位、记忆、问答和待办读写 |
| [demo_db.py](../demo_db.py) | `demo` | 练习库中依次新增、查询、更新、删除同一个键，每次暂停供 DB Browser 观察 |
| [smart_memory.py](../smart_memory.py) | `extract、original、manage` | 从当前资料提取 JSON、校验原文、暂存差异、核对确认后调用批量写入 |
| [task_queue.py](../task_queue.py) | `queue_command、submit、dispatch、control、todo_request` | 生产者。展开记忆、生成编号、投递 Redis、按会话查结果、控制任务和提取跟进标题 |
| [queue_worker.py](../queue_worker.py) | `main → prepare → step → consume` | 常驻入口二。恢复遗漏任务、领取消息、调用模型或工作流、广播进度、保存结果并确认消息 |
| [office_flow.py](../office_flow.py) | `OfficeState、delegate、build_flow、run_flow` | 定义节点输入和角色，调度分析与撰稿，按审校意见选择分支，返回状态、文稿和摘要 |

### 6.2 测试文件（9 个）

| 文件 | 验证什么 |
|---|---|
| [test_lessons.py](../test_lessons.py) | 模拟钉钉 API，检查参数、权限失败、快捷命令和重复提交保护 |
| [test_models.py](../test_models.py) | 检查云端模型配置、缺失密钥和无效提供商 |
| [test_runtime.py](../test_runtime.py) | 验证单实例锁、SDK 日志脱敏和模型耗时记录 |
| [test_first_agent.py](../test_first_agent.py) | 在模拟模型下验证草稿工具、时长分段和 Agent 调用循环 |
| [test_ding_agent.py](../test_ding_agent.py) | 覆盖自然语言分流、补充时长、跨会话隔离、确认一次、取消及过期 |
| [test_chat_memory.py](../test_chat_memory.py) | 验证重启恢复、上下文窗口、过期、去重和生成过程中清空历史 |
| [test_smart_memory.py](../test_smart_memory.py) | 检查批量提取、冲突保护、确认取消、非法输出与敏感输入拦截 |
| [test_queue.py](../test_queue.py) | 检查离线补投、会话隔离、失败处理；启用集成测试后还检查真实 Redis 的领取、广播与 ACK |
| [test_office_flow.py](../test_office_flow.py) | 检查分步继续、取消、失败重试、进程中断恢复、通知及文稿转待办入口 |

### 6.3 配置与辅助文件

- [requirements.txt](../requirements.txt) 固定 Python 依赖；[.env.example](../.env.example) 列出应用、模型配置项。实际密钥只放本机 `.env`。
- [compose.yaml](../compose.yaml) 将本机 `127.0.0.1:16379` 映射到 Redis 容器 `6379`，配置 AOF、数据卷和健康检查。
- [schema.sql](../schema.sql) 定义业务表、唯一约束、外键和索引；LangGraph 的内部检查点表由框架自己维护。

<a id="lab"></a>
## 7. 在钉钉和数据库中对照验证

### 7.1 需要启动哪些程序？

如果私聊 `帮助` 已显示 v1.0.0，`队列状态` 也有近期心跳，可直接做下面的实验。电脑重启后先打开 Docker Desktop 和 Ollama，在项目目录分别使用两个 PowerShell 终端。

**终端一**运行 Redis 和 Worker。

```powershell
Set-Location C:\Users\33633\Desktop\model\office_agent
docker compose up -d --wait
docker compose exec -T redis redis-cli PING
.\.venv\Scripts\python.exe .\queue_worker.py
```

**终端二**运行机器人。

```powershell
Set-Location C:\Users\33633\Desktop\model\office_agent
.\.venv\Scripts\python.exe .\DingWebServer.py
```

**可选终端三**在提交前监听广播。按 Ctrl+C 仅停止本终端订阅。

```powershell
Set-Location C:\Users\33633\Desktop\model\office_agent
docker compose exec -T redis redis-cli SUBSCRIBE office:progress
```

### 7.2 一次不创建真实待办的练习

练习会保存本地资料和后台任务。如果已经有「项目名称」，可直接从第 3 步开始。切换到云端时，提交前确认练习内容可以发送给相应服务商。

| 步骤 | 在钉钉私聊输入 | 观察点 |
|---|---|---|
| 1 | `保存资料 我的项目名称是青竹办公助手` | 核对预览，`memories` 尚未变化。如果原值需要保留，发 `取消保存` |
| 2 | `确认保存` | 刷新业务库 `memories`，核对键和值 |
| 3 | `分步任务 为{项目名称}设计三天的 Redis 实验，每天 60 分钟，并给出验收标准。` | 复制返回的 q- 编号。查看 `tasks.input_text` 是否已经展开项目名 |
| 4 | `任务状态` | 等待 `PAUSED`。查看当前计划，`approved` 为 0 |
| 5 | `继续任务 实际编号` | 替换“实际编号”后发送，观察 `approved` 变成 1，Redis 频道出现角色进度 |
| 6 | `任务过程`，再发 `任务结果` | 完成后比较 `notes` 与 `preview`，分别对应过程摘要与最终稿 |
| 7 | `转待办 实际编号 60分钟`，看到草稿后发 `取消` | 本地会新建一条待办流程记录。取消后不会创建远端待办 |

### 7.3 用只读 SQL 对照数据

打开 DB Browser 的「执行 SQL」。前两段选 `data/office_agent.sqlite3`，最后一段切换到 `data/office_agent.graph.sqlite3`。这两个文件的表不同。

**查长期记忆与归属。** 练习示例只列出指定键，避免查看其他资料。

```sql
SELECT m.user_pk, m.memory_key, m.memory_value,
       datetime(m.updated_at, 'unixepoch', 'localtime') AS updated_local
FROM memories AS m
WHERE m.memory_key = '项目名称'
ORDER BY m.updated_at DESC;
```

**对照业务任务和工作流。** 使用左连接保留普通后台任务。它们没有子 Agent 阶段，所以对应列为空。

```sql
SELECT t.task_id, t.conversation_pk, t.status, w.mode, w.stage,
       w.approved, t.input_text, w.notes, t.preview
FROM tasks AS t
LEFT JOIN workflow_jobs AS w ON w.task_id = t.task_id
WHERE t.task_id GLOB 'q-*'
ORDER BY t.rowid DESC
LIMIT 5;
```

**在断点库里按同一编号查记录。** 检查点数随图的执行步骤变化，不能直接当作模型调用次数。

```sql
SELECT thread_id, COUNT(*) AS checkpoint_count
FROM checkpoints
WHERE checkpoint_ns = ''
GROUP BY thread_id;
```

### 7.4 常见现象与排查顺序

| 现象 | 先检查什么 |
|---|---|
| 钉钉提示已保存，DB Browser 却看不到 | 确认标题栏是业务库，切到「浏览数据」选择 `memories` 并刷新。数据库结构页只显示字段 |
| 查询代号能命中，用「再解释一下」却没有上一轮 | 精确查询不写 `messages`。需要连续问答时用 `AI 请根据我的项目代号写一段介绍` 起头 |
| 能聊天，任务一直是 OUTBOX 或 QUEUED | 检查 `队列状态`、Redis PING 和 Worker 终端。聊天正常不能证明消费者已启动 |
| 明明有任务，Redis 流却空了 | 已暂停或已结束的消息会清理；查 `tasks.status` 和断点库 |
| 已完成却没收到通知 | 仅 `通知任务` 尝试提醒。普通或分步任务主动查询结果 |
| 想验证断点，又不想停止正式 Worker | 在项目目录单独运行下面的测试，它只结束自行启动的测试子进程 |

```powershell
.\.venv\Scripts\python.exe -m unittest test_office_flow.OfficeTests.test_process_exit -v
```

**继续阅读**　[项目入口](../README.md) · [钉钉接口手册](01-04-dingtalk.md) · [Redis 实验](12-redis.md) · [多助手工作流实验](13-16-workflow.md)
