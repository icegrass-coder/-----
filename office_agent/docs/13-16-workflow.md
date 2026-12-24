# 第十三至十六课 · 从钉钉请求到可恢复的多助手工作流

## 第十三课 · 从私聊提交任务

在机器人私聊里一次发一条，指令和正文之间留空格。

| 输入 | 结果 |
| --- | --- |
| 后台任务 用一句话解释 Redis | 沿用第十二课的单次模型调用 |
| 办公任务 给{项目名称}拟一份项目答辩提纲 | 使用本人保存的指定字段，自动完成整个工作流 |
| 分步任务 设计三天的 Redis 实验，每天一小时，每天给出一个验收目标 | 规划后暂停，保留同一个 q- 编号 |
| 通知任务 把以下材料整理成会议纪要…… | 自动执行，在原私聊尝试提醒一次完成或失败 |
| 我的任务 | 本会话最近五条任务的编号和状态 |
| 任务状态 | 最近任务的当前阶段，暂停时显示计划和可复制的指令 |
| 继续任务 q-0123456789abcdef | 继续暂停或失败的工作流，请换成实际编号 |
| 取消任务 q-0123456789abcdef | 取消未完成的多助手任务。已发出的推理可能继续运行，结果不会覆盖取消状态 |
| 任务过程 | 结束后查看计划、分析、风险与审校摘要。单项最多显示 400 字 |
| 任务结果 | 读取最终文稿 |
| 转待办 q-0123456789abcdef 60分钟 | 从本会话已完成文稿的首行取标题，交给待办 Agent 拟稿 |

状态、过程、结果都能在空格后加完整编号。不加编号时按提交时间取最近一条。
分步任务可以直接复制机器人回复的「继续任务 …」。计划有误就取消并提交新要求。
通知任务在收到首次回复成功后，每三秒检查一次，最多检查 300 次。机器人重启、会话到期、超时、投递失败时要主动查询。
通知只发状态和编号。不会把回调地址存入 Redis 或 SQLite。

## 第十四课 · 观察 LangGraph 的分支与断点

~~~mermaid
flowchart TD
  A[钉钉私聊] --> B[SQLite 与 Redis Streams]
  B --> C[Worker 领取任务]
  C --> D[主助手规划]
  D --> E{分步模式需要确认吗}
  E -->|需要| P[暂停并保存计划]
  P -->|继续任务| F[分派]
  E -->|自动| F
  F --> G[分析员]
  F --> H[风险专员]
  G --> I[撰稿人汇总]
  H --> I
  I --> J[审校员]
  J -->|通过| K[保存最终文稿]
  J -->|有修改意见| L[主助手修订一次]
  L --> K
~~~

在 [office_flow.py](../office_flow.py) 阅读 build_flow 和 run_flow。每个 q- 编号对应一条 thread_id。
业务库 data/office_agent.sqlite3 的 tasks 存状态和结果，workflow_jobs 存模式、阶段、是否已放行和过程摘要。
LangGraph 的 SqliteSaver 单独使用 data/office_agent.graph.sqlite3，首次实际工作流运行时创建。
每个图步骤同步提交检查点。Worker 异常退出后，由同名 Redis 消费者接管未 ACK 的消息，
再通过 get_state 和 invoke(None) 恢复。未提交的模型调用可能重跑。PAUSED 需要继续指令，FAILED 需修复模型等故障后手动继续。
已完成任务不会因重复投递重新生成。取消后不支持继续。

在 DB Browser 中对业务库执行只读查询。

~~~sql
SELECT t.task_id, w.mode, t.status, w.stage, w.approved, w.notes, t.preview
FROM tasks AS t JOIN workflow_jobs AS w USING(task_id)
ORDER BY t.rowid DESC LIMIT 5;
~~~

stage 是最近启动的节点，两个分支并行时以最后更新为准。status 是整体状态。
打开独立的 graph 数据库后，可查看每条线程的检查点个数。不要手动编辑二进制断点。

~~~sql
SELECT thread_id, COUNT(*) AS checkpoint_count
FROM checkpoints WHERE checkpoint_ns = '' GROUP BY thread_id;
~~~

## 第十五课 · 子 Agent 如何协作

主助手使用 Deep Agents。四个子 Agent 由 LangChain create_agent 创建，LangGraph 负责分派，分工由代码指定。
分析员与风险专员只接收需求和计划，互不依赖。撰稿人收到两份输出，审校员只读取原需求和草稿。
审校返回「通过」时直接采用草稿，否则由主助手修订一次，避免循环调用。
同一模型承担不同角色，各自有独立提示词和消息上下文。图允许两个并行分支，本机 Ollama 可能串行处理。
所有节点只做文本工作，没有联网检索或执行真实写操作的工具。请核对生成的日期、数字和引用。

## 第十六课 · 联调与运行

文稿转待办需要手动发送「转待办 编号 60分钟」，核对标题和时长后另发「确认创建」才调用真实接口。
只练习时回复「取消」。旧快捷命令「创建待办 标题」仍直接写入钉钉。
「取消保存」用于记忆预览，「取消任务 编号」只用于后台工作流。

重启电脑后，打开 Docker Desktop 和 Ollama。两个 PowerShell 都先进入 office_agent。
在新环境内先运行 .\.venv\Scripts\python.exe -m pip install -r requirements.txt 安装依赖。
终端一执行以下命令。

~~~powershell
docker compose up -d --wait
.\.venv\Scripts\python.exe .\queue_worker.py
~~~

终端二执行以下命令。

~~~powershell
.\.venv\Scripts\python.exe .\DingWebServer.py
~~~

可选终端三在提交前订阅进度。

~~~powershell
docker compose exec -T redis redis-cli SUBSCRIBE office:progress
~~~

独立演示断点恢复时用下面的测试。测试只结束它自行启动的临时进程，不影响正式 Worker。

~~~powershell
.\.venv\Scripts\python.exe -m unittest test_office_flow.OfficeTests.test_process_exit -v
~~~

完整测试需要本地 Redis，使用随机测试键和临时数据库。

~~~powershell
$env:QUEUE_TEST='1'
.\.venv\Scripts\python.exe -m unittest discover
Remove-Item Env:QUEUE_TEST
~~~

任务正文和被引用的记忆会保留在本地任务库和断点库，删除长期记忆不会清除旧任务快照。
切换到云端后，模型输入包含任务正文、已展开的资料和相关节点输出。勿录入密钥或保密资料。
当前适合单机和单 Worker，断点没有自动清理。多进程部署需另行设计租约与权限管理。
