# Deep Agents 的 Subagents：委派任务、隔离上下文

原文：[Subagents - Docs by LangChain](https://docs.langchain.com/oss/python/deepagents/subagents)。第 11 节额外补充了 `TodoListMiddleware`（Task planning，另一种 Delegation 能力）怎么和 subagents 搭配使用。对照代码：[subagent_example.py](subagent_example.py)、[tools.py](tools.py)。本文基于项目锁定的 `deepagents==0.7.53`（见 [pyproject.toml](../pyproject.toml)），标注「实测」的结论是在 Windows 11 + Python 3.13、真实调用 DeepSeek 模型跑通 [subagent_example.py](subagent_example.py) 得到的，括号里是观察到的真实工具调用。模型行为不保证逐字复现，但结构化字段和分工关系是稳定的。

## 1. Subagent 解决什么问题

主 Agent 调用一个返回大量中间结果的工具（网页搜索、读大文件、数据库查询）时，这些中间结果都会堆进主 Agent 的上下文。Subagent 把这部分"脏活"隔离开：主 Agent 只拿到子代理的最终结果，看不到子代理内部做了多少次工具调用。

| 适合用 subagent | 不适合用 subagent |
| --- | --- |
| 多步骤任务，过程会产生大量中间结果 | 一步就能做完的简单任务 |
| 需要专门指令或专门工具的子领域 | 需要保留中间上下文给后续步骤用 |
| 想用不同模型处理不同任务 | 委派本身的开销比直接做还大 |
| 想让主 Agent 专注在高层协调上 | |

## 2. 两种定义方式

`create_deep_agent(subagents=[...])` 接受一个列表，每一项是下面两种之一。

### 2.1 SubAgent（字典）

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 子代理的唯一标识；主 Agent 靠它在 `task()` 里选子代理 |
| `description` | 是 | 做什么、什么时候用；主 Agent 靠这段话决定要不要委派、委派给谁 |
| `system_prompt` | `mode="isolated"`（默认）时必填 | 子代理的指令；不继承主 Agent 的系统提示词 |
| `mode` | 否，默认 `"isolated"` | `"isolated"`：只看到委派任务本身；`"fork"`：继承主 Agent 的对话历史，见第 4 节 |
| `tools` | 否 | 不填就继承主 Agent 的工具；填了就整体替换，不是追加 |
| `model` | 否 | 不填就用主 Agent 的模型 |
| `middleware` | 否 | 额外中间件，`.name` 和内置的重名会替换内置的 |
| `response_format` | 否 | 结构化输出 schema，见第 5 节 |
| `skills` | 否 | 子代理自己的 skill 路径；`mode="fork"` 下禁止设置 |
| `permissions` | 否 | 文件系统权限规则；不填就继承主 Agent 的 |
| `interrupt_on` | 否 | 按工具配置人工审批，需要 checkpointer |

### 2.2 CompiledSubAgent（编译好的图）

更复杂的场景直接传一个已编译的 LangGraph 图，常见做法是用 `langchain.agents.create_agent(...)` 搭：这个函数本身就返回编译好的图（`CompiledStateGraph`），不用再调用 `.compile()`。

| 字段 | 必填 | 说明 |
| --- | --- | --- |
| `name` | 是 | 同 SubAgent |
| `description` | 是 | 同 SubAgent |
| `runnable` | 是 | 编译好的图，必须有状态键 `"messages"` |
| `mode` | 否 | 同 SubAgent，但图自己的系统提示词始终保留不变 |

本项目示例里的 `keyword-analyst`（见 [subagent_example.py](subagent_example.py) 的 `build_subagents()`）就是这种用法：单独用 `create_agent` 搭一个只挂了 `extract_keywords` 一个工具的小图，再包成 `CompiledSubAgent` 传给主 Agent。

## 3. 默认的 general-purpose 子代理

不管传不传 `subagents`，deep agent 总会有一个 `general-purpose` 子代理，默认带全套文件系统工具、同一个模型、同一份 skill。

- **覆盖**：在 `subagents` 列表里传一个 `name="general-purpose"` 的配置，会整体替换默认版本（不是合并）。
- **禁用**：两步都要做——`general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)`，并且不传任何其他同步子代理。`SubAgentMiddleware`（提供 `task` 工具）只有在至少存在一个同步子代理时才会挂载；两者都没有，`task` 工具就不存在。不要用 `excluded_middleware` 排除它，框架会直接报错。

本项目示例覆盖了默认版本（见 `build_subagents()` 里的 `general_purpose`），让它也能调用项目内的 `read_project_file`。**实测**：问它一个不涉及具体文件的概念性问题（"deepagents 的子代理和 LangChain 的 create_agent 是什么关系？"），主 Agent 发起了

```text
[工具] task {'description': '...', 'subagent_type': 'general-purpose'}
```

说明委派到了自定义的 `general-purpose`，不是框架内置的默认版本。

## 4. isolated 与 fork：两种上下文模式

| | isolated（默认） | fork |
| --- | --- | --- |
| 看到的上下文 | 只有委派任务描述本身 | 主 Agent 当前的有效对话历史 + 任务描述 |
| 系统提示词 | 自己的 `system_prompt`，不继承主 Agent 的 | 保留主 Agent 原本的系统提示词不变；自己的 `system_prompt`（如果设置了）会跟在任务描述里一起发出去，不会改写共享的提示词前缀，这样还能复用主 Agent 的 prompt 缓存 |
| 能不能再委派 | 可以调用 `task` 工具 | 不行，必须自己把活干完 |
| 适合 | 不需要太多背景的聚焦工作 | 接续主 Agent 已经做了一半的调查 |
| skills | 可以单独配置 | 禁止单独配置，继承主 Agent 的 |

Fork 要求 `deepagents>=0.7.13`，目前仍是 beta（实测运行时会打印 `LangChainBetaWarning: The feature \`forked subagents\` is in beta`，属于正常提示，不是报错）。

本项目示例的 `report-writer`（见 `build_subagents()`）就是 `mode: "fork"`：它不自己读文件、不自己提取关键词，而是在 `project-reader` 和 `keyword-analyst` 跑完之后，直接看到前面那段对话历史，照着里面已经有的信息整理结构化小结。

## 5. 结构化输出（response_format）

给子代理配置 `response_format`（Pydantic 模型 / `ToolStrategy` / `ProviderStrategy` / 原始 schema 都行），子代理跑完之后，主 Agent 收到的 `ToolMessage` 内容就是这份 schema 序列化后的 JSON 字符串，而不是自由文本。`mode="fork"` 的子代理不会继承主 Agent 的 `response_format`，要单独设置。

本项目示例的 `report-writer` 用了这个字段：

```python
class ProjectNote(BaseModel):
    topic: str
    summary: str
    keywords: list[str]
    open_questions: list[str]
```

**实测**：主 Agent 给用户的最终回复里转述了四个字段（主题、小结、关键词、待确认的问题），内容和 `ProjectNote` 的四个字段一一对应，证明 `report-writer` 返回的确实是这份结构化 JSON，不是随意的自由文本。

## 6. 本项目的示例长什么样

```text
test_subagent/
├── SUBAGENTS.md        本文档
├── tools.py             两个真实工具：read_project_file、extract_keywords
└── subagent_example.py  主脚本：一个主 Agent + 四个子代理
```

四个子代理，对应文档里的四种用法：

| 子代理 | 用法 | 模式 | 工具/来源 |
| --- | --- | --- | --- |
| `general-purpose` | 覆盖默认子代理（第 3 节） | isolated | `read_project_file` |
| `project-reader` | 基础 SubAgent 字典（第 2.1 节） | isolated | `read_project_file` |
| `keyword-analyst` | CompiledSubAgent（第 2.2 节） | isolated | `create_agent` 搭的子图 + `extract_keywords` |
| `report-writer` | Fork + 结构化输出（第 4、5 节） | fork | 继承主 Agent 工具；`response_format=ProjectNote` |

两个工具都是真实可运行的（见 [tools.py](tools.py)），不依赖外部服务或密钥：

- `read_project_file(relative_path, max_chars=4000)`：读本项目内的文本文件，拒绝绝对路径和包含 `..` 的路径，超长内容会截断。
- `extract_keywords(text, top_k=8)`：用 `jieba.analyse.extract_tags` 做 TF-IDF 关键词提取，项目已经依赖 `jieba`（见 [pyproject.toml](../pyproject.toml)）。

主 Agent 的系统提示词把任务分成两类：分析/总结某个具体文件时，严格按 `project-reader → keyword-analyst → report-writer` 三步走；其他杂项问题委派给 `general-purpose`。

## 7. 一次运行里发生了什么（实测）

任务：「分析一下本项目的 README.md，给出结构化小结。」（脚本默认任务）

**第一步**，主 Agent 委派读取：

```text
[工具] task {'description': '读取本项目根目录下的 README.md，原样返回其完整内容。只做读取，不要总结、评价或改写。', 'subagent_type': 'project-reader'}
```

`project-reader` 内部调用 `read_project_file`，把 README 全文原样交还。

**第二步**，主 Agent 把读到的原文整段塞进任务描述里，委派给 `keyword-analyst`：

```text
[工具] task {'description': '下面是本项目 README.md 的原文，请用 jieba 的 TF-IDF 算法提取关键词...\n\n原文如下：\n\n# Deep Agents 讲义...', 'subagent_type': 'keyword-analyst'}
```

这里能看出 `keyword-analyst` 是 `isolated` 模式：它看不到前一步的对话，所以主 Agent 得把 README 原文整段复制进任务描述里，`keyword-analyst` 才有东西可提取。`CompiledSubAgent` 内部的小图调用 `extract_keywords`，返回关键词列表。

**第三步**，主 Agent 委派 `report-writer`，**这次任务描述里没有再贴一遍原文**：

```text
[工具] task {'description': '请基于本次对话中已经发生的两步（project-reader 读到的 README.md 原文、keyword-analyst 提取的关键词），整理出一份结构化小结...', 'subagent_type': 'report-writer'}
```

因为 `report-writer` 是 `mode: "fork"`，它收到的不只是这句任务描述，还有前两步的完整对话历史——这正是 isolated 和 fork 的核心区别：前者每次都要在任务描述里重复背景信息，后者直接复用已有上下文。

**第四步**，主 Agent 收到 `report-writer` 的结构化 JSON，转述给用户：

```text
=== 最终回复 ===
以下是 report-writer 给出的结构化小结：

## 主题
Deep Agents 讲义项目 README.md 的结构化小结

## 概要
本项目是一份面向已经用过 LangChain/LangGraph 的学生的 Deep Agents 讲义……

## 关键词
Agent, agent, Redis, 模型, 用户名, 工具, ...

## 待确认的开放问题（以下是子代理提出的，供你选择是否要继续）
1. README 里多处是相对链接……是否需要进一步核对这些文件？
2. 案例要求「每年预算不超过 10 万、必须支持离线部署和单点登录」……
3. 你的实际运行环境……
```

四段内容分别对应 `ProjectNote` 的 `topic`、`summary`、`keywords`、`open_questions`，和第 5 节的 schema 一致。

## 8. 最佳实践（摘自官方文档）

- **描述要具体**：`description` 是主 Agent 挑子代理的唯一依据。"分析财务数据并给出带置信度的投资建议" 比 "处理财务相关的事" 好得多。
- **系统提示词要给够细节**：写清楚怎么用工具、输出格式要求，而不是一句笼统的角色设定。
- **工具集合尽量小**：子代理只给它需要的工具，既聚焦又安全。
- **按任务挑模型**：长文档用大上下文模型，数值分析用擅长计算的模型，`model` 字段按子代理单独设置。
- **要求返回精炼结果**：在 `system_prompt` 里明确说"只要摘要，不要原始数据和中间过程"，并给出字数上限。

## 9. 排错（摘自官方文档）

| 现象 | 先查什么 |
| --- | --- |
| 主 Agent 自己把活做了，不委派 | `description` 是不是太笼统；要不要在主 Agent 的 `system_prompt` 里明确要求"复杂任务必须用 task() 委派" |
| 用了子代理，上下文还是涨得很快 | 子代理的 `system_prompt` 有没有要求"只返回精炼摘要"；超大数据有没有先落盘再只返回摘要 |
| 委派给了不对的子代理 | 多个子代理的 `description` 是不是太像，模型分不清谁该接哪类任务 |
| fork 子代理报 `cannot set skills` | `mode="fork"` 的配置里不能出现 `skills` 字段，fork 只能继承主 Agent 的 |
| fork 子代理不肯接手，一直自己回答 | 确认主 Agent 的提示词点名了这个子代理的名字；必要时在它的 `description` 里强调"接续已有调查" |
| CompiledSubAgent 报 state 没有 `messages` | 自建的 LangGraph 图必须声明 `"messages"` 这个状态键 |

## 10. 怎么运行

```powershell
uv sync --locked
uv run --locked python test_subagent/subagent_example.py
# 或者给一个自定义任务：
uv run --locked python test_subagent/subagent_example.py "分析一下 pyproject.toml，给出结构化小结。"
```

需要配置模型（复用 [test_deepagent/course.py](../test_deepagent/course.py) 的 `course_model()`，和项目其他示例一致）：

- `COURSE_MODEL`：模型 ID。
- `OPENAI_API_KEY`：API 密钥。
- `OPENAI_BASE_URL`（或 `BASE_MODEL`）：服务地址，用官方 OpenAI 接口可省略。

`course_model()` 先找 `test_deepagent/.env`，再找项目根目录的 `.env`；都没有就用当前进程的环境变量。**注意**：桌面上已有的 `C:\Users\guaizi\Desktop\.env` 用的是 `MODEL_NAME` / `BASE_URL`（给 [20261217/test1.py](../20261217/test1.py) 直接 `load_dotenv` 用的），字段名和 `course_model()` 要求的 `COURSE_MODEL` / `OPENAI_BASE_URL` 不一样，也不在 `course_model()` 会去找的两个目录里，不能直接复用；要么新建一份用 `COURSE_MODEL` 等字段名的 `.env`，要么在进程环境变量里按 `course_model()` 的字段名设置。

模型需要支持工具调用。实测用 DeepSeek 的 `deepseek-flash`（OpenAI 兼容接口）完整跑通过一次默认任务和一次"委派给 general-purpose"的任务，详见第 3、7 节的真实工具调用记录。

## 11. 搭配 TodoListMiddleware：显式维护委派进度

Subagents 解决"谁来干活"，`TodoListMiddleware` 解决"干到哪一步了"——两者都属于官方文档说的 Delegation（委派）能力，经常配合着用：主 Agent 自己维护一份 todo 清单，清单里的每一项再对应一次委派。

### 是什么

`TodoListMiddleware` 来自 `langchain.agents.middleware`（不是 `deepagents` 自己的包），给 Agent 挂一个 `write_todos` 工具：

```python
from langchain.agents.middleware import TodoListMiddleware

agent = create_deep_agent(
    model=model,
    middleware=[TodoListMiddleware()],
)
```

一条 todo 就是 `{"content": str, "status": "pending" | "in_progress" | "completed"}`。关键限制：

- **选装件，不是默认项**。我直接看了本机 `deepagents==0.7.53` 的源码（`deepagents/graph.py` 组装 `deepagent_middleware` 列表那段），默认栈里没有它；个别 harness profile（比如源码里 Codex 风格的 profile）会自动带上，一般情况下都要自己传。
- **`write_todos` 是整表替换，不是单项编辑**，而且框架在 `after_model` 钩子里会检查：同一轮里出现两次 `write_todos` 调用就直接报错，逼模型一次只改一次。
- **清单存在 agent state 的 `todos` 键里**，不是存在消息文字里。单次 `invoke`/`stream` 过程中天然会在各步骤间延续；要跨多次 `invoke` 保留，需要配 checkpointer。
- 中间件自带一套系统提示词纪律：只有 3 步以上的复杂任务才建议用；开始一步前先标 `in_progress`，做完立刻标 `completed`（不要攒着一起改）；没做完、卡住了不能标 `completed`；最终答案必须在最后一次 `write_todos` 之后的新消息里给，`write_todos` 本身不是交付。

### 本项目怎么接入

[subagent_example.py](subagent_example.py) 的 `build_agent()` 只给**主 Agent**挂了 `TodoListMiddleware()`，没有给任何子代理单独挂：

```python
return create_deep_agent(
    model=model,
    tools=[read_project_file],
    subagents=build_subagents(model),
    middleware=[TodoListMiddleware()],
    system_prompt=(
        "...如果任务是分析或总结项目里的某个具体文件，这是一个三步任务，开始前先调用 "
        "write_todos 建立清单：\n"
        "  1. project-reader 读取文件（先标 in_progress）\n"
        "  2. keyword-analyst 提取关键词（pending）\n"
        "  3. report-writer 整理结构化小结（pending）\n"
        "  完成每一步、委派下一步之前，先调用 write_todos 把刚完成的一项标记为 "
        "completed、把下一项标记为 in_progress..."
    ),
)
```

系统提示词里显式把"project-reader → keyword-analyst → report-writer"这三步写成了初始清单，并要求每完成一步就更新一次状态，而不是指望模型自己想起来用这个工具（3 步任务正好卡在内置提示词"3 步以上才用"的门槛上，不显式提醒不一定会触发）。

`run_demo()` 用 `agent.stream(..., stream_mode="values")` 跑，而不是一次性 `invoke()`：`stream_mode="values"` 每一步都会把当前完整 state 吐出来，所以能在 `todos` 字段变化时立刻打印一行，观察到状态随时间推进的过程，而不只是跑完之后的最终清单。

### 实测：一次真实运行里 todos 的四次变化

任务同第 7 节（分析 README.md）。真实跑出来的 `write_todos` 调用和对应的 `[todos]` 行：

```text
[工具] write_todos {'todos': [
    {'content': '用 project-reader 读取 README.md 原文', 'status': 'in_progress'},
    {'content': '用 keyword-analyst 提取关键词', 'status': 'pending'},
    {'content': '用 report-writer 整理结构化小结', 'status': 'pending'}]}
[todos] [in_progress] 用 project-reader 读取 README.md 原文 | [pending] 用 keyword-analyst 提取关键词 | [pending] 用 report-writer 整理结构化小结

（委派 project-reader……）

[工具] write_todos {'todos': [
    {'content': '用 project-reader 读取 README.md 原文', 'status': 'completed'},
    {'content': '用 keyword-analyst 提取关键词', 'status': 'in_progress'},
    {'content': '用 report-writer 整理结构化小结', 'status': 'pending'}]}

（委派 keyword-analyst……）

[工具] write_todos {'todos': [
    {'content': '用 project-reader 读取 README.md 原文', 'status': 'completed'},
    {'content': '用 keyword-analyst 提取关键词', 'status': 'completed'},
    {'content': '用 report-writer 整理结构化小结', 'status': 'in_progress'}]}

（委派 report-writer……）

[工具] write_todos {'todos': [
    {'content': '用 project-reader 读取 README.md 原文', 'status': 'completed'},
    {'content': '用 keyword-analyst 提取关键词', 'status': 'completed'},
    {'content': '用 report-writer 整理结构化小结', 'status': 'completed'}]}
```

四次调用正好对应"建清单 → 第一步做完 → 第二步做完 → 第三步做完"，状态按 `pending → in_progress → completed` 的顺序推进，没有一次跳步或倒退，也没有触发"同一轮里并行调用两次 `write_todos`"的报错路径。

### 没有验证的一点

`SubAgent` 字段文档里写"`mode="fork"` 的子代理默认会继承父 Agent 传入的自定义 `middleware` 列表"。照这个说法，`report-writer`（fork 模式）理论上也会拿到 `write_todos` 工具；而 `project-reader`、`keyword-analyst`、`general-purpose` 都是 isolated 模式，不会自动继承——要给它们也配一份得在各自的 `middleware` 字段里单独传 `TodoListMiddleware()`。这一点本例没有单独验证（跑的任务里 `report-writer` 没有调用 `write_todos`，不代表它没有这个工具，只是没用到），标注在这里供参考，不作为实测结论。

## 参考

- [Subagents](https://docs.langchain.com/oss/python/deepagents/subagents)
- [Deep Agents overview（Task planning 一节）](https://docs.langchain.com/oss/python/deepagents/overview)
- [Todo list（前端渲染）](https://docs.langchain.com/oss/python/deepagents/frontend/todo-list)
- 源码：`.venv/Lib/site-packages/deepagents/middleware/subagents.py`、`.venv/Lib/site-packages/langchain/agents/middleware/todo.py`
- 本项目另一份风格相近的文档：[20261217/deepagents-skills.md](../20261217/deepagents-skills.md)
