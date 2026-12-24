# 第十二课 · 在钉钉观察 Redis 消息队列

## 先试一次

在「田周的AI」私聊发送「队列状态」，看到 Redis 连通和近期 Worker 心跳后，发送「后台任务 给我一份三天的 Redis 学习计划」。等机器人返回编号，接着发「任务状态」和「任务结果」。每条任务只生成一份文本。结果由你主动查询，普通聊天、记忆和真实待办仍使用原来的入口。

| 私聊指令 | 用途 |
| --- | --- |
| 后台任务 内容 | 提交 1 到 1800 字的独立文本，不携带历史聊天或长期记忆 |
| 我的任务 | 列出当前私聊最近 5 个后台任务 |
| 任务状态 q-编号 | 查指定任务，省略编号时查最近一条 |
| 任务结果 q-编号 | 完成后读取结果，编号请整体复制，保留 q- |
| 队列状态 | 查看 Redis 连接和 Worker 最近 210 秒的心跳，不能保证模型可用 |

## 如何启动

如果后台已经在运行，直接测试。电脑重启后先打开 Docker Desktop 和 Ollama。两个 PowerShell 终端都进入项目目录。

~~~powershell
Set-Location C:\Users\33633\Desktop\model\office_agent
~~~

终端一先启动 Redis 容器和 Worker。容器只映射本机端口 16379，使用命名卷和 AOF。

~~~powershell
docker compose up -d --wait
docker compose exec -T redis redis-cli PING
.\.venv\Scripts\python.exe .\queue_worker.py
~~~

终端二启动钉钉机器人。机器人和 Worker 各自有单实例保护。两个窗口保持运行。

~~~powershell
.\.venv\Scripts\python.exe .\DingWebServer.py
~~~

## 一条消息如何流转

1. [intent.py](../intent.py) 识别命令。[DingWebServer.py](../DingWebServer.py) 检查私聊和用户身份。
2. [task_queue.py](../task_queue.py) 用会话编号和钉钉消息 ID 生成稳定的任务编号。先插入 tasks，状态 OUTBOX。同一消息重投会命中主键，手动重新发送则是新任务。
3. XADD 将编号写入 office:jobs，状态变为 QUEUED。Redis 不可用时保留 OUTBOX，Worker 恢复后重新投递。SQLite 与 Redis 之间可能重复投递。
4. [queue_worker.py](../queue_worker.py) 用 XREADGROUP 领取消息，先处理固定消费者 local 尚未确认的任务。状态改为 RUNNING，释放数据库连接后调用 [course_model.ask](../course_model.py)。
5. Worker 把结果或失败说明保存到 tasks.preview，状态改为 DONE 或 FAILED，随后 XACK 并 XDEL。单消费组设计，处理结束的消息从流中删除。重启时对照 SQLite 补回缺失的排队任务。已完成或失败的任务不会再次调用模型。如果推理后、写库前进程中断，模型可能重新执行，因此只用于无外部写入的文本任务。
6. PUBLISH 将编号和状态发送到 office:progress。广播只供在线观察，离线期间的结果可从 SQLite 读取。

## 亲眼观察

提交前在项目目录另开 PowerShell，订阅广播。预期先看到 RUNNING，再看到 DONE 或 FAILED。按 Ctrl+C 退出订阅。

~~~powershell
docker compose exec -T redis redis-cli SUBSCRIBE office:progress
~~~

下面的命令分别查看保留的消息、已领取但尚未确认的消息、消费组状态。处理很快时，队列可能已经清空。

~~~powershell
docker compose exec -T redis redis-cli XRANGE office:jobs - + COUNT 5
docker compose exec -T redis redis-cli XPENDING office:jobs writers
docker compose exec -T redis redis-cli XINFO GROUPS office:jobs
~~~

DB Browser 打开 data/office_agent.sqlite3，点击「执行 SQL」。以下只读查询可核对最近任务。在多人环境中请注意数据库权限，任务正文和结果以明文保存。云端模式会将任务正文发送给所选模型服务。

~~~sql
SELECT task_id, status, input_text, preview,
       datetime(updated_at, 'unixepoch', 'localtime') AS updated
FROM tasks WHERE task_id GLOB 'q-*'
ORDER BY rowid DESC LIMIT 5;
~~~

## 故障实验和测试

在独立测试时，可在没有任务运行时执行 docker compose stop redis，再提交一条后台任务。观察 OUTBOX 状态，然后执行 docker compose up -d --wait，等待 Worker 自动重连。不要重复发送原消息。模型生成失败时查询会显示 FAILED，修复后需作为新任务提交。

运行集成测试使用随机 Redis 键、临时 SQLite 和模拟模型，不向钉钉发消息。

~~~powershell
$env:QUEUE_TEST='1'
.\.venv\Scripts\python.exe -m unittest test_queue -v
Remove-Item Env:QUEUE_TEST
~~~
