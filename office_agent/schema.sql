-- 第九课。Unix 秒数方便跨进程计算过期时间。
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    corp_id TEXT NOT NULL,
    user_id TEXT NOT NULL,
    nickname TEXT,
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    last_active_at INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE(corp_id, user_id)
);
CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY,
    user_pk INTEGER NOT NULL REFERENCES users(id),
    conversation_id TEXT NOT NULL,
    last_active_at INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE(user_pk, conversation_id)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY,
    conversation_pk INTEGER NOT NULL REFERENCES conversations(id),
    turn_id TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('user','assistant')),
    content TEXT NOT NULL,
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE(conversation_pk, turn_id, role)
);
CREATE INDEX IF NOT EXISTS recent_messages ON messages(conversation_pk, id);
CREATE TABLE IF NOT EXISTS memories (
    id INTEGER PRIMARY KEY,
    user_pk INTEGER NOT NULL REFERENCES users(id),
    memory_key TEXT NOT NULL,
    memory_value TEXT NOT NULL,
    updated_at INTEGER NOT NULL DEFAULT (unixepoch()),
    UNIQUE(user_pk, memory_key)
);
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY NOT NULL,
    conversation_pk INTEGER NOT NULL REFERENCES conversations(id),
    input_text TEXT NOT NULL,
    status TEXT NOT NULL,
    preview TEXT,
    external_task_id TEXT,
    created_at INTEGER NOT NULL DEFAULT (unixepoch()),
    updated_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS processed_messages (
    source_id TEXT PRIMARY KEY NOT NULL,
    conversation_pk INTEGER REFERENCES conversations(id),
    processed_at INTEGER NOT NULL DEFAULT (unixepoch())
);
CREATE TABLE IF NOT EXISTS workflow_jobs (
    task_id TEXT PRIMARY KEY NOT NULL REFERENCES tasks(task_id),
    mode TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT '等待规划',
    notes TEXT NOT NULL DEFAULT '',
    approved INTEGER NOT NULL DEFAULT 0
);
