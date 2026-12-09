"""主从（supervisor-worker）架构的 create_agent 版本。

和 主从结构.py 相比：
1. 主、从两端都用 create_agent 组装，不再手写 StateGraph、条件边和路由函数。
2. test1.py 里的中间件直接复用：
   - retry_model   ：模型失败重试 3 次，仍失败就降级到本地模型
   - retry_tool    ：工具黑名单（按 user_id 拦截）+ 失败重试
   - master_prompt ：动态系统提示词，每轮把任务板注入给主智能体
   - todo_reminder ：连续 3 轮没更新任务列表时追加提醒
   - summarization ：长对话自动摘要
3. task 工具内部用全新对话启动 worker_agent，只把最终文字交回主对话。

有 API_KEY 时主模型用 DeepSeek，失败自动降级到本地 qwen；
没有 key 时直接用本地模型，保证脚本开箱能跑。

模块划分（自上而下）：
    导入与模型 → 工具（get_weather / calculate）→ 任务板（Todo / validate_todos / render_todos）
    → 中间件（模型重试 / 空回复重试 / 工具黑名单 / 动态提示词 / 任务提醒 / 摘要）
    → 状态与提示词 → 从智能体（worker_agent + task 工具）→ 主智能体（master_agent）→ 运行入口
"""

import os
from dataclasses import dataclass
from typing import Callable, Literal

from dotenv import load_dotenv
from langchain.agents import create_agent
from langchain.agents.middleware import (
    AgentState,
    ModelRequest,
    ModelResponse,
    Runtime,
    SummarizationMiddleware,
    after_model,
    dynamic_prompt,
    wrap_model_call,
    wrap_tool_call,
)
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import ToolRuntime
from langgraph.types import Command
from pydantic import BaseModel, Field

load_dotenv()

API_KEY = os.getenv("API_KEY")

# 本地模型既做降级目标，也做没有 key 时的主模型
model_qwen = ChatOpenAI(
    model="qwen3.5:4b",
    base_url="http://127.0.0.1:11434/v1",
    api_key="111",
)

# 主模型：配了 API_KEY 就用 DeepSeek，没配就直接用本地模型，避免启动即失败
model_main = (
    ChatOpenAI(model="deepseek-flash", base_url="https://api.deepseek.com", api_key=API_KEY)
    if API_KEY
    else model_qwen
)

@dataclass
class UserContext:
    """运行上下文：权限拦截用到的 user_id。"""

    user_id: str


# 任务状态：内部只认三个英文值，模型输出中文/英文都靠 STATUS_ALIAS 归一化
PENDING = "pending"
RUNNING = "in_progress"
DONE = "completed"
STATUS_ALIAS = {
    "pending": PENDING,
    "in_progress": RUNNING,
    "completed": DONE,
    "未进行": PENDING,
    "正在进行": RUNNING,
    "完成": DONE,
}


# ---------------- 工具：从智能体可调用的真实执行器，只做查询和计算 ----------------

@tool
def get_weather(city: str) -> str:
    """查询指定城市的当前天气。"""
    # 演示用假数据：不联网，按城市名返回固定天气；查不到就给一个默认值
    data = {
        "北京": "晴，18°C，北风 2 级",
        "上海": "多云，22°C，东风 3 级",
        "广州": "小雨，26°C，南风 2 级",
    }
    return data.get(city, f"{city}：晴，20°C")


@tool
def calculate(expression: str) -> str:
    """计算只含数字和 + - * / 括号的算术表达式。"""
    # 白名单校验 + 受限 eval：拦掉乘方、字母和超长表达式，异常一律转成提示文字
    allowed = set("0123456789+-*/(). ")
    expression = (expression or "").strip()
    if not expression or len(expression) > 100:
        return "无法计算：表达式为空或过长"
    if "**" in expression:
        return "无法计算：不支持乘方运算"
    if any(ch not in allowed for ch in expression):
        return "无法计算：表达式只允许数字和 + - * / 括号"
    try:
        return str(eval(expression, {"__builtins__": {}}, {}))
    except Exception as exc:
        return f"无法计算：{exc}"


class Todo(BaseModel):
    """一条任务。模型每次提交整份列表，并自己填写状态。"""

    content: str = Field(description="任务内容")
    status: Literal["pending", "in_progress", "completed", "未进行", "正在进行", "完成"] = Field(
        description="pending 未进行，in_progress 正在进行，completed 完成"
    )


def validate_todos(todos: list) -> list[dict]:
    """整表替换，最多 20 条，只能有一个 in_progress。"""
    if not isinstance(todos, list):
        raise ValueError("todos must be a list")
    if len(todos) > 20:
        raise ValueError("Max 20 todos allowed")

    validated = []
    in_progress_count = 0
    # 逐项清洗：兼容 Pydantic 对象和 dict，统一成 {content, status}
    for index, todo in enumerate(todos):
        if isinstance(todo, Todo):
            todo = todo.model_dump()
        if not isinstance(todo, dict):
            raise ValueError(f"todos[{index}] must be an object")
        content = str(todo.get("content", "")).strip()
        status = STATUS_ALIAS.get(str(todo.get("status", PENDING)).strip(), "")
        if not content:
            raise ValueError(f"todos[{index}] requires content")
        if not status:
            raise ValueError(f"todos[{index}] has invalid status '{todo.get('status')}'")
        if status == RUNNING:
            in_progress_count += 1
        validated.append({"content": content, "status": status})

    # 同一时间只允许一项进行中，避免主智能体并行派活
    if in_progress_count > 1:
        raise ValueError("Only one todo can be in_progress at a time")
    return validated


def render_todos(todos: list[dict]) -> str:
    """把任务板渲染成文本：既给模型看，也用于控制台打印。"""
    if not todos:
        return "No todos."
    lines = []
    for todo in todos:
        marker = {PENDING: "[ ]", RUNNING: "[>]", DONE: "[x]"}[todo["status"]]
        lines.append(f"{marker} {todo['content']}")
    done = sum(todo["status"] == DONE for todo in todos)
    lines.append(f"\n({done}/{len(todos)} completed)")
    return "\n".join(lines)


# ---------------- 中间件（复用 test1.py 的思路） ----------------

@wrap_model_call
def retry_model(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse],
) -> ModelResponse:
    """模型调用失败重试 3 次，仍失败则降级到本地模型。"""
    # 前 3 次原样重试；第 3 次仍失败就用 override 把模型换成本地 qwen 再试一次
    for _ in range(3):
        try:
            return handler(request)
        except Exception:
            continue
    return handler(request.override(model=model_qwen))


BLOCKED_TOOLS = {"user1": {"delete_file", "get_weather"}}  # user_id -> 禁止调用的工具


def _is_empty_reply(message) -> bool:
    """本地小模型偶尔会返回空回复：没有文字，也没有工具调用。"""
    if getattr(message, "tool_calls", None):
        return False
    content = getattr(message, "content", "")
    if isinstance(content, str):
        return not content.strip()
    if isinstance(content, list):
        for block in content:
            text = block.get("text", "") if isinstance(block, dict) else str(block)
            if text.strip():
                return False
        return True
    return not str(content or "").strip()


NUDGES = [
    "请继续：根据当前任务，调用一个工具执行下一步；如果任务都已完成，直接用中文给出最终汇总答案。",
    "不要返回空回复。请给出中文最终答案，或调用一个工具继续任务。",
]


@wrap_model_call
def retry_empty_model(
    request: ModelRequest,
    handler: Callable[[ModelRequest], ModelResponse],
) -> ModelResponse:
    """空回复时补一条提示再问一次，替代原版 master() 里的 nudge 循环。"""
    response = handler(request)
    for nudge in NUDGES:
        if not _is_empty_reply(response.result[-1]):
            return response
        request = request.override(messages=list(request.messages) + [HumanMessage(content=nudge)])
        response = handler(request)
    return response



@wrap_tool_call
def retry_tool(
    request: ToolCallRequest,
    handler: Callable[[ToolCallRequest], ToolMessage],
) -> ToolMessage:
    """先做工具级权限校验，再对真实执行失败做重试。"""
    # 从运行上下文取 user_id，命中黑名单就直接返回拦截消息，不进入真实执行
    context = request.runtime.context
    user_id = context.get("user_id") if isinstance(context, dict) else getattr(context, "user_id", None)
    if user_id in BLOCKED_TOOLS and request.tool_call["name"] in BLOCKED_TOOLS[user_id]:
        return ToolMessage(content="工具被禁止调用", tool_call_id=request.tool_call["id"])

    last_error = None
    # 工具执行异常最多重试 3 次；仍失败就把错误文本作为工具结果返回，不抛给整张图
    for _ in range(3):
        try:
            return handler(request)
        except Exception as exc:
            last_error = exc
    return ToolMessage(content=str(last_error), tool_call_id=request.tool_call["id"])


class DuoState(AgentState):
    """create_agent 的状态只比默认多两块：任务板和轮次计数。"""

    todos: list[dict]          # 任务板：每项是 {content, status}
    rounds_since_todo: int     # 距离上次调用 todo_write 已经过了几轮


MASTER_PROMPT = """你是主智能体，自己不查天气、不算数。
用 todo_write 维护任务列表。每次调用都提交完整列表，每一项包含 content 和 status。
status 只能是 pending（未进行）、in_progress（正在进行）、completed（完成）。
同时只能有一个 in_progress。列表最多 20 项。
用 task 把当前 in_progress 的任务派给从智能体。从智能体有一份全新对话，只能查天气和做算术，
不能再调用 task，也不能改任务列表。你只能看到它的最终文字，看不到它的工具过程。

规则：
- 多步任务开始前，先 todo_write。一项设为 in_progress，其余设为 pending。
- 然后调用 task。prompt 必须自包含：从智能体看不到主对话，前面已经得到的数字要写进 prompt。
- 看到最终文字后，再 todo_write 提交整表。结果足够就改为 completed，并把下一项改为 in_progress；
  结果不够就改回 pending。
- 一次回复里只调用一个工具。
- 如果收到 <reminder>Update your todos.</reminder>，下一动作必须是 todo_write。
- 全部 completed 后，用中文汇总最终答案，不要再调用工具。
"""


@dynamic_prompt
def master_prompt(request: ModelRequest) -> str:
    """每轮把最新任务板拼进系统提示词，替代原版在 master() 里手工拼字符串。"""
    state = request.state or {}
    return f"{MASTER_PROMPT}\n\n当前任务列表：\n{render_todos(state.get('todos') or [])}"


@after_model
def todo_reminder(state: DuoState, runtime: Runtime) -> dict | None:
    """连续 3 轮没调用 todo_write 就提醒一次，替代原版 tools 节点里的计数逻辑。"""
    messages = state.get("messages") or []
    if not messages:
        return None

    # 只看最后一条模型消息：没有工具调用说明本轮不涉及任务板
    calls = getattr(messages[-1], "tool_calls", None) or []
    if not calls:
        return None
    # 本轮调用了 todo_write：任务板已更新，计数清零（原本就是 0 就不用改状态）
    if any(call["name"] == "todo_write" for call in calls):
        return {"rounds_since_todo": 0} if state.get("rounds_since_todo") else None

    # 连续 3 轮没更新任务板：追加提醒消息并重置计数
    rounds = (state.get("rounds_since_todo") or 0) + 1
    if rounds >= 3:
        return {
            "messages": [HumanMessage(content="<reminder>Update your todos.</reminder>")],
            "rounds_since_todo": 0,
        }
    return {"rounds_since_todo": rounds}


# 对话消息超过 20 条时触发摘要，压缩后只保留最近 8 条，防止上下文越滚越长
summarization_middleware = SummarizationMiddleware(
    model=model_qwen,
    trigger=("messages", 20),
    keep=("messages", 8),
)


# ---------------- 从智能体：独立 create_agent，只执行单项任务 ----------------

# 从智能体：只有查天气和算术两个工具，没有 todo_write / task，天然防止再派活
SUB_SYSTEM = "你是从智能体。完成交给你的这一项任务，然后用简短中文给出最终答案。你不能再派发任务。"

worker_agent = create_agent(
    model=model_main,
    tools=[get_weather, calculate],
    middleware=[retry_model, retry_empty_model, retry_tool],
    system_prompt=SUB_SYSTEM,
    context_schema=UserContext,
)


def _final_text(messages: list) -> str:
    """子智能体内部的工具过程不返回，只取最后一条没有工具调用的回复。"""
    # 倒序找：跳过带 tool_calls 的中间消息，遇到第一条纯文本 AI 回复就返回
    for message in reversed(messages):
        if getattr(message, "tool_calls", None):
            continue
        if getattr(message, "type", "") == "ai":
            content = message.content
            return content if isinstance(content, str) else str(content)
    return "(no summary)"


@tool
def task(prompt: str, runtime: ToolRuntime) -> str:
    """用全新对话启动从智能体，只把最终文字交回主对话。从智能体不能再调用 task。"""
    if not prompt.strip():
        return "Error: prompt is required"

    todos = list(runtime.state.get("todos") or [])
    # 只允许恰好一个 in_progress 任务被派活，防止主智能体跳过任务板直接干活
    running = [item for item in todos if item["status"] == RUNNING]
    if len(running) != 1:
        if not running:
            return "没有 in_progress 的任务。请先用 todo_write 把一项标为 in_progress。"
        return "in_progress 的任务超过一个，无法执行。"

    print("\n[Subagent started]")
    # 全新 messages 启动子智能体；context 透传 user_id，让工具黑名单在子智能体里也生效
    result = worker_agent.invoke(
        {"messages": [HumanMessage(content=prompt)]},
        context=runtime.context,  # 把权限上下文透传给子智能体
        config={"recursion_limit": 20},
    )
    for message in result["messages"]:
        for call in getattr(message, "tool_calls", None) or []:
            print(f"  [sub] {call['name']}: {call['args']}")
    print("[Subagent done]")
    return _final_text(result["messages"])


@tool
def todo_write(todos: list[Todo], runtime: ToolRuntime) -> Command:
    """提交完整任务列表并更新每项状态。根据最新执行结果改写整表，不要只改一条。"""
    tool_call_id = runtime.tool_call_id or ""
    # 校验失败不抛异常，而是把错误作为 ToolMessage 回给模型，让它自己修正后重试
    try:
        validated = validate_todos(todos)
    except ValueError as exc:
        return Command(update={
            "messages": [ToolMessage(content=f"Error: {exc}", tool_call_id=tool_call_id)],
        })

    # 成功时用 Command 一次更新三样：工具消息、任务板、提醒计数
    return Command(update={
        "messages": [ToolMessage(content=render_todos(validated), tool_call_id=tool_call_id)],
        "todos": validated,
        "rounds_since_todo": 0,
    })


# ---------------- 主智能体 ----------------

# 主智能体：主模型 + 任务板/派活两个工具 + DuoState + 全部中间件
# 中间件顺序：模型重试/空回复兜底在外，权限与工具重试居中，提示词、任务提醒、摘要在内
master_agent = create_agent(
    model=model_main,
    tools=[todo_write, task],
    state_schema=DuoState,
    context_schema=UserContext,
    middleware=[retry_model, retry_empty_model, retry_tool, master_prompt, todo_reminder, summarization_middleware],
)


# ---------------- 运行：逐节点打印主/从智能体的完整执行过程 ----------------

def _show(message) -> None:
    """把一条消息压缩成一行控制台输出，便于观察整个循环。"""
    tool_calls = getattr(message, "tool_calls", None)
    # 模型发起工具调用：打印成 -> 工具名(参数)
    if tool_calls:
        for call in tool_calls:
            print(f"  -> {call['name']}({call['args']})")
        return
    # 工具返回结果：打印成 <- 工具名: 内容
    if getattr(message, "type", "") == "tool":
        print(f"  <- {message.name}: {message.content}")
        return
    # 普通文字回复
    print(f"  {message.content}")


if __name__ == "__main__":
    # 两段式问题：先查天气拿气温，再做乘法，正好覆盖“派活 + 子智能体”两步
    question = "北京今天天气怎么样？如果气温是数字，再帮我算气温乘以 2 是多少。"

    # updates 模式下每个 chunk 形如 {节点名: 该节点产出的状态增量}
    for chunk in master_agent.stream(
        {
            "messages": [HumanMessage(content=question)],
            "todos": [],
            "rounds_since_todo": 0,
        },
        context=UserContext(user_id="demo_user"),  # 改成 "user1" 可验证工具黑名单
        config={"recursion_limit": 40},
        stream_mode="updates",
    ):
        for node, update in chunk.items():
            print(f"\n[{node}]")
            if not isinstance(update, dict):
                continue
            if update.get("todos") is not None:
                print(render_todos(update["todos"]))
            messages = update.get("messages") or []
            if messages:
                _show(messages[-1])
