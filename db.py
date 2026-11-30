import argparse
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"
SAMPLE_DATA_PATH = ROOT_DIR / "data" / "sample-data.json"


def get_db_path() -> str:
    return os.getenv("FLAGPOLE_DB", str(ROOT_DIR / "flagpole.db"))


def utc_now_ms() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def get_conn(db_path: Optional[str] = None) -> sqlite3.Connection:
    path = db_path or get_db_path()
    conn = sqlite3.connect(path, timeout=5.0, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def _create_tables(conn: sqlite3.Connection) -> None:
    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn.executescript(schema_sql)


def _seed_in_tx(conn: sqlite3.Connection, sample_path: Path = SAMPLE_DATA_PATH) -> int:
    data = json.loads(sample_path.read_text(encoding="utf-8"))
    ts = utc_now_ms()

    for uid in data["demo_users"]:
        conn.execute(
            "INSERT INTO demo_users (id, name) VALUES (?, ?)",
            (uid, uid.capitalize()),
        )

    for f in data["flags"]:
        conn.execute(
            """
            INSERT INTO flags (key, description, enabled, rollout_pct, rev, archived, created_at, updated_at)
            VALUES (?, ?, ?, ?, 1, 0, ?, ?)
            """,
            (f["key"], f.get("description", ""), int(f["enabled"]), int(f["rollout_pct"]), ts, ts),
        )
        conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'created', NULL, ?, 'seed', 'Initial seed data')
            """,
            (ts, f["key"], f"enabled={int(f['enabled'])}, rollout_pct={int(f['rollout_pct'])}"),
        )

    for ov in data.get("overrides", []):
        conn.execute(
            """
            INSERT INTO overrides (flag_key, user_id, value, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (ov["flag_key"], ov["user_id"], int(ov["value"]), ts),
        )
        conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'override', NULL, ?, 'seed', 'Initial seed override')
            """,
            (ts, ov["flag_key"], f"{ov['user_id']}={int(ov['value'])}"),
        )

    row = conn.execute("SELECT COALESCE(MAX(version), 0) AS head FROM changes").fetchone()
    return int(row["head"])


def init_db(db_path: Optional[str] = None) -> None:
    conn = get_conn(db_path)
    try:
        _create_tables(conn)
        count = conn.execute("SELECT COUNT(*) AS c FROM demo_users").fetchone()["c"]
        if count == 0:
            conn.execute("BEGIN IMMEDIATE")
            try:
                _seed_in_tx(conn)
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
    finally:
        conn.close()


def reset_db(db_path: Optional[str] = None) -> int:
    conn = get_conn(db_path)
    try:
        _create_tables(conn)
        conn.execute("BEGIN IMMEDIATE")
        try:
            conn.execute("DELETE FROM overrides")
            conn.execute("DELETE FROM changes")
            conn.execute("DELETE FROM flags")
            conn.execute("DELETE FROM demo_users")
            conn.execute("DELETE FROM sqlite_sequence WHERE name = 'changes'")
            head = _seed_in_tx(conn)
            conn.execute("COMMIT")
            return head
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="FlagPole database helper")
    parser.add_argument("--reset", action="store_true", help="wipe database and re-seed from sample-data.json")
    args = parser.parse_args()

    if args.reset:
        head = reset_db()
        print(f"Database reset complete. Current version: v{head}")
    else:
        init_db()
        print("Database initialized.")
