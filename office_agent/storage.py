"""第九课。每次操作独立连接，网络请求期间不持有 SQLite 写锁。"""
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "data" / "office_agent.sqlite3"


@contextmanager
def connect(path):
    with closing(sqlite3.connect(path, timeout=5)) as conn:
        conn.execute("PRAGMA foreign_keys=ON")
        with conn:
            yield conn


def initialize(path=DB):
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.executescript((ROOT / "schema.sql").read_text(encoding="utf8"))
        old = ROOT / "processed.sqlite3"
        if path == DB and old.exists() and not c.execute("PRAGMA user_version").fetchone()[0]:
            with closing(sqlite3.connect(old.as_uri() + "?mode=ro", uri=True)) as legacy:
                c.executemany("INSERT OR IGNORE INTO processed_messages(source_id) VALUES (?)",
                              legacy.execute("SELECT id FROM seen"))
            c.execute("PRAGMA user_version=1")
        return [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")]


class Store:
    def __init__(self, path, key, nickname=None):
        self.path = path
        corp, conv, staff = key
        with connect(path) as c:
            self.uid = c.execute("""
                INSERT INTO users(corp_id,user_id,nickname) VALUES (?,?,?)
                ON CONFLICT(corp_id,user_id) DO UPDATE SET last_active_at=unixepoch(),
                    nickname=coalesce(excluded.nickname,users.nickname) RETURNING id
            """, (corp or "", staff, nickname)).fetchone()[0]
            self.cid = c.execute("""
                INSERT INTO conversations(user_pk,conversation_id) VALUES (?,?)
                ON CONFLICT(user_pk,conversation_id) DO UPDATE SET last_active_at=unixepoch()
                RETURNING id
            """, (self.uid, conv or "")).fetchone()[0]

    def claim(self, source):
        with connect(self.path) as c:
            return c.execute("INSERT OR IGNORE INTO processed_messages(source_id,conversation_pk) VALUES (?,?)",
                             (source, self.cid)).rowcount == 1

    def remember(self, name, value):
        self.save_facts({name: value})

    def save_facts(self, values, expected=None):
        """先锁定写事务再核对预览旧值，整批提交或全部放弃。"""
        with connect(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            if expected is not None:
                for name in values:
                    row = c.execute("SELECT memory_value FROM memories WHERE user_pk=? AND memory_key=?",
                                    (self.uid, name)).fetchone()
                    if (row[0] if row else None) != expected[name]:
                        return False
            c.executemany("""INSERT INTO memories(user_pk,memory_key,memory_value) VALUES(?,?,?)
                ON CONFLICT(user_pk,memory_key) DO UPDATE SET memory_value=excluded.memory_value,
                updated_at=unixepoch()""", ((self.uid, k, v) for k, v in values.items()))
            return True

    def forget(self, name):
        with connect(self.path) as c:
            return c.execute("DELETE FROM memories WHERE user_pk=? AND memory_key=?", (self.uid, name)).rowcount

    def lookup(self, name):
        with connect(self.path) as c:
            row = c.execute("SELECT memory_value FROM memories WHERE user_pk=? AND memory_key=?",
                            (self.uid, name)).fetchone()
            return row[0] if row else None

    def facts(self, limit=10):
        with connect(self.path) as c:
            return c.execute("""SELECT memory_key,memory_value FROM memories
                WHERE user_pk=? ORDER BY updated_at DESC,id DESC LIMIT ?""", (self.uid, limit)).fetchall()

    def clear(self):
        with connect(self.path) as c:
            c.execute("DELETE FROM messages WHERE conversation_pk=?", (self.cid,))

    def history(self, ttl, limit):
        with connect(self.path) as c:
            # 闲置时间从最近一轮成功问答开始计算，整段上下文一起过期。
            c.execute("""DELETE FROM messages WHERE conversation_pk=? AND
                (SELECT max(created_at) FROM messages WHERE conversation_pk=?)<=unixepoch()-?""",
                      (self.cid, self.cid, ttl))
            rows = c.execute("""SELECT turn_id,content,created_at FROM messages
                WHERE conversation_pk=? ORDER BY id DESC LIMIT ?""", (self.cid, limit*2)).fetchall()
        return [(q[0], q[1], a[1]) for a,q in zip(rows[::2], rows[1::2]) if q[0]==a[0]][::-1]

    def save_turn(self, turn, question, answer, limit):
        with connect(self.path) as c:
            c.executemany("INSERT INTO messages(conversation_pk,turn_id,role,content) VALUES(?,?,?,?)",
                          [(self.cid, turn, "user", question), (self.cid, turn, "assistant", answer)])
            c.execute("""DELETE FROM messages WHERE conversation_pk=? AND id NOT IN
                (SELECT id FROM messages WHERE conversation_pk=? ORDER BY id DESC LIMIT ?)""",
                      (self.cid, self.cid, limit*2))

    def task(self, source, question, status, preview=None, external=None):
        with connect(self.path) as c:
            c.execute("""INSERT INTO tasks(task_id,conversation_pk,input_text,status,preview,external_task_id)
                VALUES(?,?,?,?,?,?) ON CONFLICT(task_id) DO UPDATE SET status=excluded.status,
                preview=coalesce(excluded.preview,tasks.preview),external_task_id=excluded.external_task_id,
                updated_at=unixepoch() WHERE tasks.conversation_pk=excluded.conversation_pk""",
                      (source, self.cid, question, status, preview, external))

    def summary(self):
        with connect(self.path) as c:
            counts = [c.execute(f"SELECT count(*) FROM {table} WHERE conversation_pk=?", (self.cid,)).fetchone()[0]
                      for table in ("messages","tasks","processed_messages")]
            facts = c.execute("SELECT count(*) FROM memories WHERE user_pk=?", (self.uid,)).fetchone()[0]
            last = c.execute("SELECT status FROM tasks WHERE conversation_pk=? ORDER BY rowid DESC LIMIT 1",
                             (self.cid,)).fetchone()
        return (f"SQLite · 本人用户编号 {self.uid}，会话编号 {self.cid}\n"
                f"消息 {counts[0]} 条，长期记忆 {facts} 条，任务 {counts[1]} 条，去重记录 {counts[2]} 条\n"
                f"最近任务状态：{last[0] if last else '暂无'}")


if __name__ == "__main__":
    print(DB, initialize())
