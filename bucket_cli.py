import argparse
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.evaluate import Flag, bucket, evaluate

DEMO_USERS = ["asha", "ben", "chen", "dev", "ela", "farah", "gopi", "hina", "isha", "jay"]


def main():
    parser = argparse.ArgumentParser(description="Print FlagPole bucket table for a flag and rollout %")
    parser.add_argument("flag_key", nargs="?", default="new_checkout", help="Flag key (default: new_checkout)")
    parser.add_argument("rollout_pct", nargs="?", type=int, default=50, help="Rollout percentage 0..100 (default: 50)")
    parser.add_argument("--distribution", action="store_true", help="Also check 10,000 synthetic users (user0..user9999)")
    args = parser.parse_args()

    flag = Flag(key=args.flag_key, enabled=True, rollout_pct=args.rollout_pct)
    print(f"Flag: {args.flag_key} | Rollout: {args.rollout_pct}%")
    print("-" * 62)
    print(f"{'User':<8} {'md5[:8]':<10} {'Bucket':<8} {'Result':<7} Reason")
    print("-" * 62)

    on_count = 0
    for user in DEMO_USERS:
        h8 = hashlib.md5(f"{args.flag_key}:{user}".encode("utf-8")).hexdigest()[:8]
        b = bucket(args.flag_key, user)
        val, reason = evaluate(flag, user)
        if val:
            on_count += 1
        print(f"{user:<8} {h8:<10} {b:<8} {'on' if val else 'off':<7} {reason}")

    print("-" * 62)
    print(f"Users on: {on_count} of {len(DEMO_USERS)}")

    if args.distribution:
        total = 10000
        hits = sum(1 for i in range(total) if bucket(args.flag_key, f"user{i}") < args.rollout_pct)
        print(f"Synthetic check (user0..user9999): {hits} of {total} ({hits / total * 100:.1f}%)")


if __name__ == "__main__":
    main()
