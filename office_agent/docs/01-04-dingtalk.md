# 钉钉办公助手｜前四课接口手册

适用目录为 `model/office_agent`。示例使用占位符，实测记录来自本项目联调。只列项目使用的字段，完整参数见各节官方文档。

| 目标 | 入口 | 成功依据 |
|---|---|---|
| [1. 获取凭证](#token) | [get_access_token.py](../get_access_token.py) | 返回 accessToken 和 expireIn |
| [2. 查询本人](#user) | [get_user_info.py](../get_user_info.py) | 返回 result.unionid |
| [3. 创建应用待办](#todo) | [create_todo.py](../create_todo.py) | 返回 id，客户端核对标题 |
| [4. 私聊下指令](#bot) | [DingWebServer.py](../DingWebServer.py) | 收到回复，待我处理可查 |
| [排错记录](#debug) | [离线测试](../test_lessons.py) | 区分 HTTP、业务码及客户端展示 |

## 运行准备

PowerShell 直接使用项目解释器，避免外层虚拟环境和 Activate.ps1 的执行策略问题。首次安装才需要执行 uv pip install。

~~~powershell
Set-Location C:\Users\33633\Desktop\model\office_agent
uv pip install --python .\.venv\Scripts\python.exe -r requirements.txt
~~~

同目录 .env 保留 DINGDING_ID 和 DINGDING_SECRET。不要提交 .env、打印完整响应或分享带 Token 的 URL。以下 Python 片段用于对照源文件，命令行练习按表中脚本运行即可。

<a id="token"></a>
## 第一课 · 应用身份认证

[官方文档 · 获取企业内部应用的 access_token](https://open.dingtalk.com/document/development/obtain-orgapp-token)

~~~powershell
.\.venv\Scripts\python.exe .\get_access_token.py
~~~

- POST `https://api.dingtalk.com/v1.0/oauth2/accessToken`
- 使用企业内部应用自己的 Client ID 和 Client Secret。获取凭证后，通讯录和待办接口还要分别授权。
- 三个 POST 请求都用 requests 的 json 参数，自动设置 Content-Type 为 application/json。

~~~python
from get_access_token import credentials, post_json
key, secret = credentials()
data = post_json("获取凭证", "https://api.dingtalk.com/v1.0/oauth2/accessToken",
                 json={"appKey": key, "appSecret": secret})
token, seconds = data["accessToken"], data["expireIn"]
~~~

| 字段 | 方向和类型 | 含义 |
|---|---|---|
| appKey | 请求，字符串 | DINGDING_ID |
| appSecret | 请求，字符串 | DINGDING_SECRET |
| accessToken | 响应，字符串 | 后续业务请求使用的应用凭证 |
| expireIn | 响应，秒数 | 按实际响应读取有效期 |

实测获取成功，脱敏响应为 `{"accessToken":"<隐藏>","expireIn":7200}`。本次有效期 2 小时。程序退出后变量释放，后续脚本会自行申请凭证。

<a id="user"></a>
## 第二课 · 从 UserId 找到 UnionId

[官方文档 · 查询用户详情](https://open.dingtalk.com/document/development/query-user-details)

先运行第四课机器人，私聊发送 **我的ID**。只复制冒号后的值，保留前导零和短横线。另开同目录终端运行以下命令。

~~~powershell
.\.venv\Scripts\python.exe .\get_user_info.py
~~~

- POST `https://oapi.dingtalk.com/topapi/v2/user/get`
- 应用权限为成员信息读权限 `qyapi_get_member`，通讯录范围需包含本人。
- Query 传 access_token，JSON Body 传 userid。无需手机号查询权限。

~~~python
from get_access_token import get_access_token, post_json
token, _ = get_access_token()
data = post_json("查询用户", "https://oapi.dingtalk.com/topapi/v2/user/get",
                 params={"access_token": token}, json={"userid": input("UserId > ").strip()})
union_id = data["result"]["unionid"]
~~~

成功响应结构示例为 `{"errcode":0,"result":{"userid":"<UserId>","unionid":"<UnionId>"}}`。实际已查到本人 UnionId。这里的 post_json 会先检查业务错误。

| 标识 | 来源 | 用法 |
|---|---|---|
| UserId | 本组织机器人回调 senderStaffId | 企业内用户标识，作为字符串传入查询接口 |
| UnionId | 查询结果 result.unionid | 第三课放入路径、操作人、创建人及执行人字段 |
| msgId | 每条聊天消息的编号 | 去重，不用于指定用户 |
| sourceId / id | 本地生成 / 钉钉响应 | 来源编号和服务器待办编号分别保存，不能互换 |

<a id="todo"></a>
## 第三课 · 用 Python 创建应用待办

[官方文档 · 创建钉钉待办任务](https://open.dingtalk.com/document/development/add-dingtalk-to-do-task) · [个人待办接口](https://open.dingtalk.com/document/development/api-createpersonaltodotask)

~~~powershell
.\.venv\Scripts\python.exe .\create_todo.py
~~~

输入自己的 UserId 和标题，核对程序查到的 UnionId。输入 **确认** 会创建真实任务，直接回车取消。

| 对比 | 本项目使用的应用待办 | 个人待办 |
|---|---|---|
| POST 地址 | https://api.dingtalk.com/v1.0/todo/users/{unionId}/tasks | https://api.dingtalk.com/v1.0/todo/users/me/personalTasks |
| 写权限 | Todo.Todo.Write | Todo.PersonalTodo.Write |
| 身份 | 应用凭证和指定用户 | 用户个人授权，本项目未接入 |
| 详情 | detailUrl 打开外部详情页 | 钉钉标准任务页 |

Todo.Todo.Read 用于读取，创建使用写权限。OA 审批的同名历史接口用于另一种业务。下表对应 create_todo() 的实际请求。

| 位置 | 字段 | 示例值或来源 |
|---|---|---|
| Path | unionId | 第二课结果，经 URL 编码 |
| Query | operatorId | 本人 UnionId |
| Header | x-acs-dingtalk-access-token | 第一课的 token |
| Header | Content-Type | application/json |
| Body | subject、sourceId | 标题、来源编号 |
| Body | creatorId、executorIds | 本人 UnionId 和包含本人的数组 |
| Body | detailUrl.appUrl、detailUrl.pcUrl | 本课暂用官方学习资料，正式应用应使用业务详情地址 |

~~~python
from uuid import uuid4
from create_todo import create_for_user
user_id = input("本人的 UserId > ").strip()
if input("创建真实待办？输入确认 > ") == "确认":
    task_id = create_for_user(user_id, "阅读钉钉待办接口文档", uuid4().hex)
~~~

成功响应所用字段为 `{"id":"<待办ID>"}`。程序未取得 id 时不会报告成功。实测客户端可见「第三课：阅读钉钉待办接口文档」，来源为田周的AI。当前未设置截止时间、提醒或优先级。

<a id="bot"></a>
## 第四课 · Stream 机器人调用前三课

[官方 Python SDK](https://github.com/open-dingtalk/dingtalk-stream-sdk-python)

~~~powershell
.\.venv\Scripts\python.exe .\DingWebServer.py
~~~

启用机器人能力及 Stream 模式，应用对测试账号可见。SDK 使用应用凭证建立长连接，注册 ChatbotMessage.TOPIC。回调由 SDK 投递，无需自己提供 HTTP 接收地址。reply_text 通过会话的 sessionWebhook 发送文本，勿记录该地址。ACK 是回调处理确认，待办结果仍看业务接口的 id。

| 回调字段 | 用途 |
|---|---|
| msgtype、text.content | 仅处理 text，去除首尾空格 |
| conversationType、senderStaffId | 本项目要求单聊值 1，提取发送者 |
| chatbotCorpId、senderCorpId | 有机器人企业标识时校验企业一致 |
| msgId | 和用户 ID 一起生成稳定的 UUID，写入本地去重表 |

| 聊天内容 | 结果 |
|---|---|
| 帮助 | 列出指令 |
| 我的ID | 私聊返回本人的 UserId |
| 创建待办 | 提示补充标题 |
| 创建待办 学习 Redis | **立即创建真实待办，无二次确认** |
| 111 | Hello, world! |
| AI 解释消息队列 | 第五课新增，仅本机模型回答 |

~~~python
from DingWebServer import handle_text
print(handle_text({"text": {"content": "帮助"}}))  # 仅本地解析，无写入
~~~

调用顺序为 process → handle_text → claim_once → create_for_user → get_access_token → get_union_id → create_todo → reply_text → ACK。SQLite 在提交前记录来源编号，失败也保留。相同消息重投会跳过，手动重发会获得新编号。程序仍在回调内等待结果，尚未使用 Redis。

实测聊天返回创建成功，14:14 的第四课任务可搜索并出现在「待我处理」。界面标为「个人待办」，第三课显示应用来源。截图不足以说明当时运行的进程发送了哪些字段，不能据此推断使用了个人授权接口。

<a id="debug"></a>
## 排错速查

| 现象 | 下一步 |
|---|---|
| HTTP 200，errcode 88 | 看 errmsg 中的 subcode 和 requiredScopes。HTTP 成功不保证业务成功，88 本身不足以确定缺哪项权限。 |
| 本次 subcode 60011 | 明确缺 qyapi_get_member。在开发者后台进入对应应用 → 权限管理 → 搜索权限点 → 开通成员信息读权限 → 确认范围包含本人。重跑第二课后成功取得 UnionId。 |
| 超时或非 JSON | 区分连接、读取和响应解码。旧提示合并过这些错误，当时第二次失败的原因无法确定。 |
| 可搜索但优先处理没有 | 清空搜索，检查待我处理、分类和筛选。实测待我处理有 3 条，优先处理有 2 条，无法确认刷新延迟。 |
| 写请求结果不确定 | 先搜标题、核对时间与执行人。不要直接重发，新的消息可能再建一条。 |
| 修改代码后行为未变 | Ctrl+C 关闭旧进程，只启动一个新版实例。 |

离线回归测试运行 `.\.venv\Scripts\python.exe -m unittest -v test_lessons`。不会连接钉钉或创建任务。
