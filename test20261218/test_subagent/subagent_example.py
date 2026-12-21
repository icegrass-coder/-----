"""演示 deepagents 的 subagents 用法，对照 SUBAGENTS.md。

一次运行里串联了文档中的六种用法：
1. 覆盖默认的 general-purpose 子代理。
2. 自定义的隔离（isolated）SubAgent：project-reader。
3. CompiledSubAgent：keyword-analyst，用 langchain.agents.create_agent 单独搭的子图。
4. Forked 子代理：report-writer，继承父代理已有的对话。
5. 结构化输出：report-writer 用 response_format 返回 JSON，而不是自由文本。
6. TodoListMiddleware：主 Agent 用 write_todos 显式维护三步委派的任务清单。

运行前配置模型（复用 test_deepagent/course.py 的 course_model()）：
在环境变量或 .env 中设置 COURSE_MODEL、OPENAI_API_KEY，按需设置 OPENAI_BASE_URL（或 BASE_MODEL）。
模型需要支持工具调用。

用法：
    uv run --locked python test_subagent/subagent_example.py ["你的任务"]
"""

from __future__ import annotations

import sys
from pathlib import Path

from pydantic import BaseModel, Field

PROJECT_DIR = Path(__file__).resolve().parent.parent
# course_model() 定义在 test_deepagent/course.py 里，不是一个包，直接把目录加进搜索路径。
sys.path.insert(0, str(PROJECT_DIR / "test_deepagent"))
from course import course_model
from deepagents import CompiledSubAgent, create_deep_agent  # noqa: E402
from langchain.agents import create_agent  # noqa: E402
from langchain.agents.middleware import TodoListMiddleware  # noqa: E402
from langchain_core.messages import AIMessage  # noqa: E402

from tools import extract_keywords, read_project_file  # noqa: E402

DEFAULT_TASK = "分析一下本项目的 README.md，给出结构化小结。"


class ProjectNote(BaseModel):
    """report-writer 子代理的结构化返回值。"""

    topic: str = Field(description="这次小结的主题，一句话概括")
    summary: str = Field(description="三句话以内的小结")
    keywords: list[str] = Field(description="前面步骤提炼出的关键词")
    open_questions: list[str] = Field(
        description="仍不确定、需要用户确认的问题；没有就给空列表"
    )


def build_subagents(model) -> list:
    # 1) 覆盖默认的 general-purpose 子代理，让它也能读项目文件。
    #    不传就会用框架内置的默认版本；传了同名的就会替换它。
    general_purpose = {
        "name": "general-purpose",
        "description": "通用子代理，处理没有更专精子代理适合的杂项任务。",
        "system_prompt": "你是通用助手子代理。按父代理交给你的任务给出简洁、聚焦的结果。",
        "tools": [read_project_file],
    }

    # 2) 基础的隔离（isolated，默认模式）SubAgent：只负责读文件，不做总结。
    project_reader = {
        "name": "project-reader",
        "description": (
            "读取本项目内指定的文本文件（如 README.md、pyproject.toml），原样返回内容。"
            "只做读取，不做总结或评价；需要别的子代理处理读到的内容时再单独委派。"
        ),
        "system_prompt": (
            "你是项目文件读取员。根据任务判断要读哪个文件，调用 read_project_file 读取，"
            "然后把原始内容如实返回；不要自己总结、不要编造文件里没有的内容。"
        ),
        "tools": [read_project_file],
    }

    # 3) CompiledSubAgent：用 create_agent 单独搭的子图，只做关键词提取。
    #    create_agent 返回的已经是编译好的图，可以直接当 runnable 用。
    keyword_graph = create_agent(
        model=model,
        tools=[extract_keywords],
        system_prompt=(
            "你是关键词提取员。收到一段文本后调用 extract_keywords 提取关键词，"
            "只返回关键词列表本身，不要展开解释。"
        ),
        name="keyword-analyst",
    )
    keyword_analyst = CompiledSubAgent(
        name="keyword-analyst",
        description=(
            "从给定文本中提取关键词，使用 jieba 的 TF-IDF 算法。"
            "输入应为一段已经拿到手的中文或中英混排文本，不会自己去读文件。"
        ),
        runnable=keyword_graph,
    )

    # 4) Forked 子代理：继承父代理已有的对话（包括前两步的读取结果），
    #    负责把这些内容整理成结构化小结。response_format 让它返回 JSON 而不是自由文本。
    report_writer = {
        "name": "report-writer",
        "description": (
            "在父代理已经读取文件、提取过关键词之后，接着对话整理出结构化小结。"
            "只适合接续已有上下文的收尾工作，不能独立完成调研（看不到任务描述之外的信息）。"
        ),
        "mode": "fork",
        "system_prompt": (
            "基于前面对话里已经收集到的信息整理出结构化小结："
            "topic 一句话概括任务；summary 三句话以内；"
            "keywords 用前面子代理给出的关键词；"
            "open_questions 列出还不确定、需要用户确认的点，没有就给空列表。"
        ),
        "response_format": ProjectNote,
    }

    return [general_purpose, project_reader, keyword_analyst, report_writer]


def build_agent():
    model = course_model()
    return create_deep_agent(
        model=model,
        # 主代理自己也能读文件；report-writer 走 fork 模式，默认会继承这份工具列表。
        tools=[read_project_file],
        subagents=build_subagents(model),
        # TodoListMiddleware 是选装件：deepagents>=0.7 默认不带，要自己传。
        # 只加给主 Agent——它负责按顺序委派，适合用 todo 清单跟踪三步进度。
        middleware=[TodoListMiddleware()],
        system_prompt=(
            "你是项目分析协调者，不要自己直接回答用户问题，必须通过 task() 委派给子代理：\n"
            "- 如果任务是分析或总结项目里的某个具体文件，这是一个三步任务，开始前先调用 "
            "write_todos 建立清单：\n"
            "  1. project-reader 读取文件（先标 in_progress）\n"
            "  2. keyword-analyst 提取关键词（pending）\n"
            "  3. report-writer 整理结构化小结（pending）\n"
            "  完成每一步、委派下一步之前，先调用 write_todos 把刚完成的一项标记为 "
            "completed、把下一项标记为 in_progress；不要一次性把全部标完。具体执行：\n"
            "  a. 调用 project-reader，读取用户提到的文件（没提到就读 README.md）。\n"
            "  b. 把读到的原文交给 keyword-analyst，提取关键词。\n"
            "  c. 调用 report-writer（fork 模式的子代理），让它基于前两步已经发生的对话"
            "整理出结构化小结；不要在调用前自己转述内容给它，它能看到完整的历史。\n"
            "  d. 把 report-writer 返回的结构化结果转述给用户，不要自己重新编造内容。\n"
            "- 其他不需要读取或总结具体文件的杂项问题，直接委派给 general-purpose 子代理处理，"
            "不用建 todo 清单。"
        ),
    )


def run_demo(agent, task: str) -> dict:
    """用 stream_mode='values' 跑一次任务，边跑边打印工具调用和 todos 状态变化。"""
    previous_todos: list | None = None
    final_state: dict = {}
    for state in agent.stream(
        {"messages": [{"role": "user", "content": task}]},
        config={"configurable": {"thread_id": "subagent-demo"}},
        stream_mode="values",
    ):
        final_state = state
        messages = state.get("messages", [])
        if messages and isinstance(messages[-1], AIMessage):
            for call in messages[-1].tool_calls:
                print(f"[工具] {call['name']} {call['args']}")

        todos = state.get("todos")
        if todos is not None and todos != previous_todos:
            rendered = " | ".join(f"[{t['status']}] {t['content']}" for t in todos)
            print(f"[todos] {rendered}")
            previous_todos = todos

    return final_state


def main() -> None:
    if not __package__:
        sys.path.insert(0, str(Path(__file__).resolve().parent))

    task = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_TASK
    agent = build_agent()
    result = run_demo(agent, task)
    print("\n=== 最终回复 ===")
    print(result["messages"][-1].text)


if __name__ == "__main__":
    main()
