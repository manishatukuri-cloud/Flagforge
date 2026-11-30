import argparse
import json
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from app.db import get_conn, init_db
from app.flags import create_flag, list_flags, set_override, update_flag


def export_flags(out_path: Path) -> None:
    init_db()
    conn = get_conn()
    try:
        flags = list_flags(conn, include_archived=False)["flags"]
        ov_rows = conn.execute("SELECT flag_key, user_id, value FROM overrides ORDER BY flag_key, user_id").fetchall()
        payload = {
            "flags": [
                {
                    "key": f["key"],
                    "description": f["description"],
                    "enabled": f["enabled"],
                    "rollout_pct": f["rollout_pct"],
                }
                for f in flags
            ],
            "overrides": [
                {"flag_key": r["flag_key"], "user_id": r["user_id"], "value": bool(r["value"])}
                for r in ov_rows
            ],
        }
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Exported {len(payload['flags'])} flags and {len(payload['overrides'])} overrides to {out_path}")
    finally:
        conn.close()


def import_flags(in_path: Path) -> None:
    init_db()
    data = json.loads(in_path.read_text(encoding="utf-8"))
    conn = get_conn()
    try:
        existing = {f["key"]: f for f in list_flags(conn, include_archived=True)["flags"]}
        created = 0
        updated = 0

        for item in data.get("flags", []):
            key = item["key"]
            if key not in existing:
                f = create_flag(conn, key, item.get("description", ""), actor="import")
                created += 1
                if item.get("enabled") or item.get("rollout_pct", 100) != 100:
                    update_flag(
                        conn,
                        key,
                        rev=f["rev"],
                        enabled=bool(item.get("enabled", False)),
                        rollout_pct=int(item.get("rollout_pct", 100)),
                        note="Imported from JSON",
                        actor="import",
                    )
            else:
                cur = existing[key]
                if not cur["archived"] and (
                    cur["enabled"] != bool(item["enabled"]) or cur["rollout_pct"] != int(item["rollout_pct"])
                ):
                    update_flag(
                        conn,
                        key,
                        rev=cur["rev"],
                        enabled=bool(item["enabled"]),
                        rollout_pct=int(item["rollout_pct"]),
                        note="Imported from JSON",
                        actor="import",
                    )
                    updated += 1

        for ov in data.get("overrides", []):
            try:
                set_override(conn, ov["flag_key"], ov["user_id"], bool(ov["value"]), actor="import")
            except Exception:
                pass

        print(f"Import complete: {created} created, {updated} updated.")
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="Export or import FlagPole flags as JSON")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_exp = sub.add_parser("export", help="Export flags to JSON")
    p_exp.add_argument("file", nargs="?", default="flags.json")

    p_imp = sub.add_parser("import", help="Import flags from JSON")
    p_imp.add_argument("file", nargs="?", default="flags.json")

    args = parser.parse_args()
    if args.cmd == "export":
        export_flags(Path(args.file))
    else:
        import_flags(Path(args.file))


if __name__ == "__main__":
    main()
