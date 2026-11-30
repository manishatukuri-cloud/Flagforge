CREATE TABLE IF NOT EXISTS demo_users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS flags (
    key TEXT PRIMARY KEY,
    description TEXT NOT NULL DEFAULT '',
    enabled INTEGER NOT NULL DEFAULT 0,
    rollout_pct INTEGER NOT NULL DEFAULT 100,
    rev INTEGER NOT NULL DEFAULT 1,
    archived INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS overrides (
    flag_key TEXT NOT NULL REFERENCES flags(key),
    user_id TEXT NOT NULL REFERENCES demo_users(id),
    value INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (flag_key, user_id)
);

CREATE TABLE IF NOT EXISTS changes (
    version INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    flag_key TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    actor TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_changes_flag_ver ON changes(flag_key, version DESC);
