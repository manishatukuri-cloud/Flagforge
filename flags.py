import re
import sqlite3
import time
from typing import Any, Dict, List, Optional

from app.db import utc_now_ms
from app.evaluate import Flag, bucket, evaluate

KEY_RE = re.compile(r"^[a-z][a-z0-9_]{2,39}$")
MAX_ACTIVE_FLAGS = 50
MAX_TEXT_LEN = 200
RECENT_EVAL_WINDOW_SEC = 300

# tracks last time each flag was evaluated so Flag Detail can warn before archiving
_last_evaluated: Dict[str, float] = {}


class FlagError(Exception):
    def __init__(self, status_code: int, error: str, detail: str, extra: Optional[Dict[str, Any]] = None):
        self.status_code = status_code
        self.error = error
        self.detail = detail
        self.extra = extra or {}
        super().__init__(detail)


def _row_to_flag(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "key": row["key"],
        "description": row["description"],
        "enabled": bool(row["enabled"]),
        "rollout_pct": int(row["rollout_pct"]),
        "rev": int(row["rev"]),
        "archived": bool(row["archived"]),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _row_to_change(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "version": int(row["version"]),
        "ts": row["ts"],
        "flag_key": row["flag_key"],
        "field": row["field"],
        "old_value": row["old_value"],
        "new_value": row["new_value"],
        "actor": row["actor"],
        "note": row["note"],
    }


def get_head(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(version), 0) AS head FROM changes").fetchone()
    return int(row["head"])


def health_info(conn: sqlite3.Connection) -> Dict[str, Any]:
    active_count = conn.execute("SELECT COUNT(*) AS c FROM flags WHERE archived = 0").fetchone()["c"]
    return {
        "status": "ok",
        "flags": int(active_count),
        "head": get_head(conn),
    }


def list_users(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute("SELECT id FROM demo_users ORDER BY id ASC").fetchall()
    return [r["id"] for r in rows]


def list_flags(conn: sqlite3.Connection, include_archived: bool = False) -> Dict[str, Any]:
    head = get_head(conn)
    if include_archived:
        rows = conn.execute("SELECT * FROM flags ORDER BY archived ASC, key ASC").fetchall()
    else:
        rows = conn.execute("SELECT * FROM flags WHERE archived = 0 ORDER BY key ASC").fetchall()

    # fetch latest actor per flag so the board can display "12s ago, by admin"
    actor_rows = conn.execute(
        """
        SELECT c.flag_key, c.actor
        FROM changes c
        INNER JOIN (
            SELECT flag_key, MAX(version) AS max_ver FROM changes GROUP BY flag_key
        ) latest ON c.flag_key = latest.flag_key AND c.version = latest.max_ver
        """
    ).fetchall()
    actors = {r["flag_key"]: r["actor"] for r in actor_rows}

    items = []
    for r in rows:
        item = _row_to_flag(r)
        item["last_actor"] = actors.get(r["key"], "seed")
        items.append(item)

    return {"head": head, "flags": items}


def get_flag_detail(conn: sqlite3.Connection, key: str) -> Dict[str, Any]:
    row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise FlagError(404, "flag_not_found", f"Flag '{key}' does not exist.")

    ov_rows = conn.execute(
        "SELECT user_id, value, created_at FROM overrides WHERE flag_key = ? ORDER BY user_id ASC",
        (key,),
    ).fetchall()
    overrides = [
        {"user_id": r["user_id"], "value": bool(r["value"]), "created_at": r["created_at"]}
        for r in ov_rows
    ]

    hist_rows = conn.execute(
        "SELECT * FROM changes WHERE flag_key = ? ORDER BY version DESC LIMIT 50",
        (key,),
    ).fetchall()
    history = [_row_to_change(r) for r in hist_rows]

    users = list_users(conn)
    buckets = {u: bucket(key, u) for u in users}

    last_seen = _last_evaluated.get(key)
    evaluated_recently = bool(last_seen and (time.time() - last_seen) <= RECENT_EVAL_WINDOW_SEC)

    result = _row_to_flag(row)
    result["overrides"] = overrides
    result["history"] = history
    result["buckets"] = buckets
    result["evaluated_recently"] = evaluated_recently
    return result


def create_flag(conn: sqlite3.Connection, key: str, description: str = "", actor: str = "admin") -> Dict[str, Any]:
    key = key.strip()
    description = description.strip()

    if not KEY_RE.match(key):
        raise FlagError(
            400,
            "invalid_key",
            "Use 3 to 40 lowercase letters, digits or _, starting with a letter.",
        )

    if len(description) > MAX_TEXT_LEN:
        raise FlagError(400, "invalid_description", f"Description must be at most {MAX_TEXT_LEN} characters.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        existing = conn.execute("SELECT key FROM flags WHERE key = ?", (key,)).fetchone()
        if existing is not None:
            raise FlagError(409, "flag_exists", f"A flag with key '{key}' already exists.")

        active_count = conn.execute("SELECT COUNT(*) AS c FROM flags WHERE archived = 0").fetchone()["c"]
        if active_count >= MAX_ACTIVE_FLAGS:
            raise FlagError(400, "flag_limit_reached", f"Maximum of {MAX_ACTIVE_FLAGS} active flags reached.")

        ts = utc_now_ms()
        conn.execute(
            """
            INSERT INTO flags (key, description, enabled, rollout_pct, rev, archived, created_at, updated_at)
            VALUES (?, ?, 0, 100, 1, 0, ?, ?)
            """,
            (key, description, ts, ts),
        )
        cur = conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'created', NULL, 'enabled=0, rollout_pct=100', ?, '')
            """,
            (ts, key, actor),
        )
        version = int(cur.lastrowid)
        row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    out = _row_to_flag(row)
    out["version"] = version
    return out


def update_flag(
    conn: sqlite3.Connection,
    key: str,
    rev: int,
    enabled: Optional[bool] = None,
    rollout_pct: Optional[int] = None,
    note: str = "",
    actor: str = "admin",
) -> Dict[str, Any]:
    note = (note or "").strip()
    if len(note) > MAX_TEXT_LEN:
        raise FlagError(400, "invalid_note", f"Note must be at most {MAX_TEXT_LEN} characters.")

    if rollout_pct is not None and (rollout_pct < 0 or rollout_pct > 100):
        raise FlagError(400, "out_of_range", "rollout_pct must be between 0 and 100.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
        if row is None:
            raise FlagError(404, "flag_not_found", f"Flag '{key}' does not exist.")

        if row["archived"]:
            raise FlagError(409, "already_archived", f"Flag '{key}' is archived and cannot be modified.")

        current_flag = _row_to_flag(row)
        if int(row["rev"]) != int(rev):
            raise FlagError(
                409,
                "stale_rev",
                "Someone else changed this flag. Reload and try again.",
                extra={"current": current_flag},
            )

        new_enabled = int(row["enabled"]) if enabled is None else int(bool(enabled))
        new_rollout = int(row["rollout_pct"]) if rollout_pct is None else int(rollout_pct)

        changed_fields = []
        if new_enabled != int(row["enabled"]):
            changed_fields.append(("enabled", str(int(row["enabled"])), str(new_enabled)))
        if new_rollout != int(row["rollout_pct"]):
            changed_fields.append(("rollout_pct", str(int(row["rollout_pct"])), str(new_rollout)))

        if not changed_fields:
            raise FlagError(400, "nothing_to_change", "No values changed.")

        ts = utc_now_ms()
        new_rev = int(row["rev"]) + 1
        conn.execute(
            """
            UPDATE flags
            SET enabled = ?, rollout_pct = ?, rev = ?, updated_at = ?
            WHERE key = ?
            """,
            (new_enabled, new_rollout, new_rev, ts, key),
        )

        last_version = 0
        for field_name, old_val, new_val in changed_fields:
            cur = conn.execute(
                """
                INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, key, field_name, old_val, new_val, actor, note),
            )
            last_version = int(cur.lastrowid)

        updated_row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    out = _row_to_flag(updated_row)
    out["version"] = last_version
    return out


def archive_flag(conn: sqlite3.Connection, key: str, note: str = "", actor: str = "admin") -> Dict[str, Any]:
    note = (note or "").strip()
    if len(note) > MAX_TEXT_LEN:
        raise FlagError(400, "invalid_note", f"Note must be at most {MAX_TEXT_LEN} characters.")

    conn.execute("BEGIN IMMEDIATE")
    try:
        row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
        if row is None:
            raise FlagError(404, "flag_not_found", f"Flag '{key}' does not exist.")
        if row["archived"]:
            raise FlagError(409, "already_archived", f"Flag '{key}' is already archived.")

        ts = utc_now_ms()
        new_rev = int(row["rev"]) + 1
        conn.execute(
            "UPDATE flags SET archived = 1, rev = ?, updated_at = ? WHERE key = ?",
            (new_rev, ts, key),
        )
        cur = conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'archived', '0', '1', ?, ?)
            """,
            (ts, key, actor, note),
        )
        version = int(cur.lastrowid)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {"key": key, "archived": True, "version": version}


def set_override(
    conn: sqlite3.Connection,
    key: str,
    user_id: str,
    value: bool,
    actor: str = "admin",
) -> Dict[str, Any]:
    int_val = int(bool(value))
    conn.execute("BEGIN IMMEDIATE")
    try:
        flag_row = conn.execute("SELECT * FROM flags WHERE key = ?", (key,)).fetchone()
        if flag_row is None:
            raise FlagError(404, "flag_not_found", f"Flag '{key}' does not exist.")
        if flag_row["archived"]:
            raise FlagError(409, "already_archived", f"Flag '{key}' is archived.")

        user_row = conn.execute("SELECT id FROM demo_users WHERE id = ?", (user_id,)).fetchone()
        if user_row is None:
            raise FlagError(404, "unknown_user", f"Demo user '{user_id}' does not exist.")

        existing = conn.execute(
            "SELECT value FROM overrides WHERE flag_key = ? AND user_id = ?",
            (key, user_id),
        ).fetchone()

        if existing is not None and int(existing["value"]) == int_val:
            raise FlagError(400, "nothing_to_change", "Override already has that value.")

        ts = utc_now_ms()
        old_val = None if existing is None else f"{user_id}={int(existing['value'])}"
        new_val = f"{user_id}={int_val}"

        conn.execute(
            """
            INSERT INTO overrides (flag_key, user_id, value, created_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(flag_key, user_id) DO UPDATE SET value = excluded.value, created_at = excluded.created_at
            """,
            (key, user_id, int_val, ts),
        )
        cur = conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'override', ?, ?, ?, '')
            """,
            (ts, key, old_val, new_val, actor),
        )
        version = int(cur.lastrowid)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {"key": key, "user": user_id, "value": bool(int_val), "version": version}


def delete_override(conn: sqlite3.Connection, key: str, user_id: str, actor: str = "admin") -> Dict[str, Any]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        flag_row = conn.execute("SELECT key FROM flags WHERE key = ?", (key,)).fetchone()
        if flag_row is None:
            raise FlagError(404, "flag_not_found", f"Flag '{key}' does not exist.")

        existing = conn.execute(
            "SELECT value FROM overrides WHERE flag_key = ? AND user_id = ?",
            (key, user_id),
        ).fetchone()
        if existing is None:
            raise FlagError(404, "override_not_found", f"No override for user '{user_id}' on flag '{key}'.")

        ts = utc_now_ms()
        old_val = f"{user_id}={int(existing['value'])}"
        conn.execute("DELETE FROM overrides WHERE flag_key = ? AND user_id = ?", (key, user_id))
        cur = conn.execute(
            """
            INSERT INTO changes (ts, flag_key, field, old_value, new_value, actor, note)
            VALUES (?, ?, 'override', ?, 'removed', ?, '')
            """,
            (ts, key, old_val, actor),
        )
        version = int(cur.lastrowid)
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {"key": key, "user": user_id, "removed": True, "version": version}


def evaluate_for_user(conn: sqlite3.Connection, user_id: str) -> Dict[str, Any]:
    conn.execute("BEGIN")
    try:
        user_row = conn.execute("SELECT id FROM demo_users WHERE id = ?", (user_id,)).fetchone()
        if user_row is None:
            raise FlagError(404, "unknown_user", f"Demo user '{user_id}' does not exist.")

        version = get_head(conn)
        flag_rows = conn.execute("SELECT * FROM flags WHERE archived = 0 ORDER BY key ASC").fetchall()
        ov_rows = conn.execute(
            "SELECT flag_key, value FROM overrides WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    ov_by_flag = {r["flag_key"]: {user_id: bool(r["value"])} for r in ov_rows}
    flags_out: Dict[str, bool] = {}
    reasons_out: Dict[str, str] = {}
    now_ts = time.time()

    for r in flag_rows:
        flag_obj = Flag(
            key=r["key"],
            enabled=bool(r["enabled"]),
            rollout_pct=int(r["rollout_pct"]),
            archived=bool(r["archived"]),
        )
        val, reason = evaluate(flag_obj, user_id, ov_by_flag.get(r["key"]))
        flags_out[r["key"]] = val
        reasons_out[r["key"]] = reason
        _last_evaluated[r["key"]] = now_ts

    return {
        "version": version,
        "user": user_id,
        "flags": flags_out,
        "reasons": reasons_out,
    }


def get_changes(
    conn: sqlite3.Connection,
    since: int = 0,
    limit: int = 500,
    flag_key: Optional[str] = None,
) -> Dict[str, Any]:
    if since < 0:
        raise FlagError(400, "bad_since", "Parameter 'since' must be 0 or greater.")
    if limit < 1 or limit > 500:
        raise FlagError(400, "bad_limit", "Parameter 'limit' must be between 1 and 500.")

    conn.execute("BEGIN")
    try:
        head = get_head(conn)
        if since > head:
            raise FlagError(
                409,
                "reset_required",
                f"Client version {since} is ahead of server head {head}. Reload snapshot.",
            )

        if flag_key:
            rows = conn.execute(
                "SELECT * FROM changes WHERE version > ? AND flag_key = ? ORDER BY version ASC LIMIT ?",
                (since, flag_key, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM changes WHERE version > ? ORDER BY version ASC LIMIT ?",
                (since, limit),
            ).fetchall()
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise

    return {
        "head": head,
        "events": [_row_to_change(r) for r in rows],
    }
