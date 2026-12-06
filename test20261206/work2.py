"""Text-to-SQL 流水线（对应图：用户问题 → 意图/权限校验 → Schema 检索 → SQL 生成
→ 多层 SQL 校验 → EXPLAIN + 执行 → 结果校验 → 自然语言回答）。

图结构：
    START → guard ──拒绝──→ answer → END
              └─→ retrieve → gen_sql → validate_sql ──通过──→ execute → check_result ──正常──→ answer
                                  ↑          │                        │
                                  └─失败回流──┘                        └─空/异常回流─→ gen_sql

实现要点：
1. 权限前置：guard 先确定 allowed_tables，retrieve 只检索这些表。
2. 三层校验：只读关键字 → 表白名单 → sqlite EXPLAIN（校验语法与字段是否存在）。
3. 报错回流：本轮失败原因写进 sql_errors，下一轮生成 SQL 时带给模型。
4. 两个独立计数器 sql_retries / exec_retries，超过上限就结束，避免死循环。
"""

import re
import sqlite3
from pathlib import Path
from typing import TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_ollama import ChatOllama
from langgraph.graph import END, START, StateGraph

# ---------------- 演示数据库 ----------------

DB = sqlite3.connect(":memory:")


def init_db() -> None:
    DB.executescript(
        """
        CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, city TEXT, signup_at TEXT);
        CREATE TABLE orders(id INTEGER PRIMARY KEY, user_id INTEGER, amount REAL, created_at TEXT);
        CREATE TABLE products(id INTEGER PRIMARY KEY, name TEXT, price REAL, stock INTEGER);
        """
    )
    DB.executemany(
        "INSERT INTO users VALUES (?, ?, ?, ?)",
        [
            (1, "小王", "北京", "2025-01-05"),
            (2, "小李", "上海", "2025-02-11"),
            (3, "小张", "北京", "2025-03-20"),
            (4, "小赵", "深圳", "2025-05-08"),
        ],
    )
    DB.executemany(
        "INSERT INTO orders VALUES (?, ?, ?, ?)",
        [
            (1, 1, 99.0, "2025-06-01"),
            (2, 1, 200.5, "2025-06-15"),
            (3, 2, 58.0, "2025-07-02"),
            (4, 3, 320.0, "2025-07-19"),
        ],
    )
    DB.executemany(
        "INSERT INTO products VALUES (?, ?, ?, ?)",
        [
            (1, "键盘", 199.0, 30),
            (2, "鼠标", 89.0, 55),
        ],
    )
    DB.commit()


init_db()

# 表名 → 中文别名，用于检索和权限判断
ALL_TABLES = {"users": ["用户"], "orders": ["订单"], "products": ["商品", "产品"]}
# 当前演示用户的权限：只能查 users / orders
CURRENT_USER = "analyst"
USER_TABLES = {"analyst": ["users", "orders"]}

FORBIDDEN_WORDS = ["删除", "删掉", "修改", "插入", "新增", "清空", "drop", "delete",
                   "update", "insert", "truncate", "alter"]
MAX_SQL_RETRIES = 3
MAX_EXEC_RETRIES = 2
MAX_ROWS = 100


class State(TypedDict):
    question: str
    allowed_tables: list[str]   # 权限校验结果
    schema_context: str         # 检索到的表结构
    sql: str
    sql_errors: list[str]       # 本轮失败原因（回流时带给生成节点）
    rows: list
    columns: list
    answer: str
    status: str                 # ok / rejected / failed / empty / error
    sql_retries: int
    exec_retries: int


model = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)

GEN_PROMPT = SystemMessage(content=(
    "你是 SQLite 专家。根据给定的表结构和用户问题，只输出一条 SELECT 语句。"
    "不要输出解释、不要使用 markdown 代码块，只能用给定的表和字段。"
))
ANSWER_PROMPT = SystemMessage(content=(
    "你是数据分析助手。根据用户问题、SQL 和查询结果，用中文简洁回答。"
    "如果结果为空，就说明没有查询到数据。"
))


# ---------------- 节点 ----------------

def guard(state: State) -> dict:
    """意图/权限校验：拦截写操作和无权访问的表。"""
    question = state["question"]
    lowered = question.lower()
    if any(word in lowered for word in FORBIDDEN_WORDS):
        return {"status": "rejected",
                "answer": "只能执行查询类问题，不能做删除、修改、插入等写操作。"}

    allowed = USER_TABLES[CURRENT_USER]
    denied = [
        table for table in ALL_TABLES
        if table not in allowed and any(alias in question for alias in ALL_TABLES[table])
    ]
    if denied:
        return {"status": "rejected",
                "answer": f"当前用户无权访问表：{', '.join(denied)}，"
                          f"只能查询：{', '.join(allowed)}。"}

    print(f"[guard] 用户={CURRENT_USER} 允许的表={allowed}")
    return {"status": "ok", "allowed_tables": allowed}


def route_guard(state: State) -> str:
    return "answer" if state.get("status") == "rejected" else "retrieve"


def retrieve(state: State) -> dict:
    """Schema 检索：只挑和问题相关的表，减少给模型的噪音。"""
    question = state["question"]
    allowed = state["allowed_tables"]
    picked = []
    for table in allowed:
        columns = [row[1] for row in DB.execute(f"PRAGMA table_info({table})")]
        if (table in question
                or any(alias in question for alias in ALL_TABLES[table])
                or any(column in question for column in columns)):
            picked.append(table)
    picked = picked or allowed

    parts = []
    for table in picked:
        columns = [row[1] for row in DB.execute(f"PRAGMA table_info({table})")]
        sample = DB.execute(f"SELECT * FROM {table} LIMIT 2").fetchall()
        parts.append(f"表 {table}({', '.join(columns)})\n示例数据：{sample}")
    schema_context = "\n\n".join(parts)
    print(f"[retrieve] 命中表={picked}")
    return {"schema_context": schema_context}


def _clean_sql(content: str) -> str:
    """去掉 markdown 代码块，只保留第一条 SQL。"""
    text = (content or "").strip()
    text = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", text).strip()
    match = re.search(r"(?is)\b(select|with)\b.*", text)
    if not match:
        return ""
    sql = match.group(0).strip()
    return sql.split(";")[0].strip()


def gen_sql(state: State) -> dict:
    """SQL 生成：把问题、schema、上次报错一起交给模型。"""
    retries = state.get("sql_retries", 0) + 1
    errors = [e for e in (state.get("sql_errors") or []) if e]
    prompt = (
        f"可用表结构：\n{state['schema_context']}\n\n"
        f"用户问题：{state['question']}\n"
    )
    if errors:
        prompt += f"上一次失败原因：{errors[-1]}\n请修正后重新生成。\n"
    prompt += "只输出一条 SQLite SELECT 语句。"

    try:
        reply = model.invoke([GEN_PROMPT, HumanMessage(content=prompt)])
        sql = _clean_sql(reply.content)
    except Exception as exc:  # 模型不可用时也要让流程继续走到校验失败分支
        sql = ""
        errors.append(f"模型调用失败：{exc}")

    print(f"[gen_sql] 第 {retries} 次生成：{sql or '（空）'}")
    return {"sql": sql, "sql_retries": retries, "sql_errors": errors[-3:]}


def _tables_in(sql: str) -> list[str]:
    """粗略提取 FROM / JOIN 后面的表名。"""
    found = re.findall(r"(?i)\b(?:from|join)\s+([a-zA-Z_]\w*)", sql)
    return list(dict.fromkeys(name.lower() for name in found))


def validate_sql(state: State) -> dict:
    """多层 SQL 校验：只读 → 表白名单 → 语法与字段存在。"""
    sql = (state.get("sql") or "").strip()
    errors: list[str] = []
    if not sql:
        errors.append("模型没有返回 SQL")
        if state.get("sql_retries", 0) >= MAX_SQL_RETRIES:
            return {"sql_errors": errors, "status": "failed"}
        return {"sql_errors": errors}

    if not re.match(r"(?is)^\s*(select|with)\b", sql):
        errors.append("只允许 SELECT / WITH 查询")
    if any(word in sql.lower() for word in FORBIDDEN_WORDS):
        errors.append("SQL 包含被禁止的写操作关键字")

    denied = [t for t in _tables_in(sql) if t not in state.get("allowed_tables", [])]
    if denied:
        errors.append(f"SQL 访问了无权或不存在的表：{', '.join(denied)}")

    if not errors:
        try:
            DB.execute("EXPLAIN " + sql)  # 让 sqlite 校验语法、表和字段
        except sqlite3.Error as exc:
            errors.append(f"SQL 校验失败：{exc}")

    print(f"[validate] {'通过' if not errors else '失败：' + errors[-1]}")
    exhausted = bool(errors) and state.get("sql_retries", 0) >= MAX_SQL_RETRIES
    return {"sql_errors": errors, "status": "failed"} if exhausted else {"sql_errors": errors}


def route_validate(state: State) -> str:
    if not state.get("sql_errors"):
        return "execute"
    if state.get("sql_retries", 0) >= MAX_SQL_RETRIES:
        return "answer"
    return "gen_sql"


def execute(state: State) -> dict:
    """EXPLAIN + 执行：自动补 LIMIT，再真正取数。"""
    sql = state["sql"]
    if "limit" not in sql.lower():
        sql = f"{sql} LIMIT {MAX_ROWS}"

    plan = DB.execute("EXPLAIN QUERY PLAN " + sql).fetchall()
    full_scan = any("SCAN" in str(row[3]).upper() for row in plan)

    try:
        cursor = DB.execute(sql)
        rows = cursor.fetchmany(MAX_ROWS)
        columns = [item[0] for item in cursor.description] if cursor.description else []
    except sqlite3.Error as exc:
        print(f"[execute] 失败：{exc}")
        return {"status": "error", "rows": [], "columns": [],
                "sql_errors": [f"执行失败：{exc}"]}

    print(f"[execute] 返回 {len(rows)} 行{'（全表扫描）' if full_scan else ''}")
    return {"sql": sql, "rows": rows, "columns": columns, "status": "ok"}


def check_result(state: State) -> dict:
    """结果校验：区分正常 / 空结果 / 执行异常。"""
    if state.get("status") == "error":
        return {"status": "error", "exec_retries": state.get("exec_retries", 0) + 1}
    if not state.get("rows"):
        print("[check] 查询结果为空")
        return {"status": "empty", "exec_retries": state.get("exec_retries", 0) + 1}
    return {"status": "ok"}


def route_result(state: State) -> str:
    if state.get("status") == "ok":
        return "answer"
    if state.get("exec_retries", 0) >= MAX_EXEC_RETRIES:
        return "answer"
    return "gen_sql"


def answer(state: State) -> dict:
    """自然语言回答：把结果翻译成中文，失败时给出原因。"""
    status = state.get("status")
    errors = state.get("sql_errors") or []

    if status == "rejected":
        return {"answer": state.get("answer", "该问题不允许查询。")}
    if status in {"error", "failed"}:
        return {"answer": "抱歉，没能生成可执行的 SQL。原因："
                          + (errors[-1] if errors else "未知错误")}
    if status == "empty":
        return {"answer": "SQL 执行成功，但没有查询到匹配的数据。"}

    preview = [dict(zip(state.get("columns", []), row)) for row in state.get("rows", [])[:10]]
    prompt = (
        f"用户问题：{state['question']}\n"
        f"执行的 SQL：{state['sql']}\n"
        f"查询结果（最多 10 行）：{preview}\n"
        "请用中文简要回答用户。"
    )
    try:
        reply = model.invoke([ANSWER_PROMPT, HumanMessage(content=prompt)])
        text = (reply.content or "").strip()
    except Exception:
        text = ""
    return {"answer": text or f"查询到 {len(state.get('rows', []))} 行：{preview}"}


# ---------------- 建图 ----------------

graph = StateGraph(State)

graph.add_node("guard", guard)              # 意图/权限校验
graph.add_node("retrieve", retrieve)        # Schema 检索
graph.add_node("gen_sql", gen_sql)          # SQL 生成
graph.add_node("validate_sql", validate_sql)  # 多层 SQL 校验
graph.add_node("execute", execute)          # EXPLAIN + 执行
graph.add_node("check_result", check_result)  # 结果校验
graph.add_node("answer", answer)            # 自然语言回答

graph.add_edge(START, "guard")
graph.add_conditional_edges("guard", route_guard, ["retrieve", "answer"])
graph.add_edge("retrieve", "gen_sql")
graph.add_edge("gen_sql", "validate_sql")
graph.add_conditional_edges("validate_sql", route_validate, ["execute", "gen_sql", "answer"])
graph.add_edge("execute", "check_result")
graph.add_conditional_edges("check_result", route_result, ["answer", "gen_sql"])
graph.add_edge("answer", END)

compiled_graph = graph.compile()

out = Path(__file__).resolve().parent / "graph_work2.png"
compiled_graph.get_graph().draw_mermaid_png(output_file_path=str(out))


# ---------------- 交互 ----------------

def new_state(question: str) -> dict:
    return {
        "question": question,
        "allowed_tables": [],
        "schema_context": "",
        "sql": "",
        "sql_errors": [],
        "rows": [],
        "columns": [],
        "answer": "",
        "status": "",
        "sql_retries": 0,
        "exec_retries": 0,
    }


print("输入 exit / quit 退出。试试：北京有多少用户、订单总额是多少、删除用户 1、商品库存")
while True:
    try:
        question = input("\n你: ").strip()
    except (EOFError, KeyboardInterrupt):
        break
    if question.lower() in {"exit", "quit", "q"}:
        break
    if not question:
        continue

    result = compiled_graph.invoke(new_state(question))
    print(f"bot: {result.get('answer')}")
