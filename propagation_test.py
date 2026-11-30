import argparse
import asyncio
import math
import os
import random
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List

import httpx

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))
from app.auth import get_admin_key, get_client_key

DEMO_USERS = ["asha", "ben", "chen", "dev", "ela", "farah", "gopi", "hina", "isha", "jay"]
TOGGLE_FLAGS = ["promo_banner", "new_checkout", "recommendations", "chat_support", "dark_mode"]


def parse_utc_ms(ts_str: str) -> float:
    dt = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
    return dt.timestamp() * 1000.0


def now_utc_ms() -> float:
    return datetime.now(timezone.utc).timestamp() * 1000.0


def percentile(sorted_vals: List[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, math.ceil((p / 100.0) * len(sorted_vals)) - 1))
    return sorted_vals[idx]


async def run_client(
    client_id: int,
    user: str,
    http: httpx.AsyncClient,
    client_headers: Dict[str, str],
    start_version: int,
    poll_sec: float,
    stop_event: asyncio.Event,
    final_head_holder: Dict[str, int],
) -> Dict:
    version = start_version
    seen_versions: List[int] = []
    latencies_ms: List[float] = []
    gaps = 0
    duplicates = 0
    snapshot = {}

    # initial evaluate
    r = await http.get(f"/api/evaluate?user={user}", headers=client_headers)
    r.raise_for_status()
    eval_data = r.json()
    snapshot = eval_data["flags"]
    version = eval_data["version"]

    while True:
        try:
            res = await http.get(f"/api/changes?since={version}", headers=client_headers)
            recv_ms = now_utc_ms()
            if res.status_code == 200:
                payload = res.json()
                events = payload["events"]
                for i, ev in enumerate(events):
                    expected = version + 1 + i
                    if ev["version"] != expected:
                        gaps += 1
                    if ev["version"] in seen_versions:
                        duplicates += 1
                    seen_versions.append(ev["version"])
                    lat = max(0.0, recv_ms - parse_utc_ms(ev["ts"]))
                    latencies_ms.append(lat)

                if events:
                    version = events[-1]["version"]
                    ev_res = await http.get(f"/api/evaluate?user={user}", headers=client_headers)
                    ev_res.raise_for_status()
                    snapshot = ev_res.json()["flags"]
        except Exception:
            gaps += 1

        if stop_event.is_set() and version >= final_head_holder["head"]:
            break
        await asyncio.sleep(poll_sec)

    # final consistency check against server
    check_res = await http.get(f"/api/evaluate?user={user}", headers=client_headers)
    check_res.raise_for_status()
    server_flags = check_res.json()["flags"]

    return {
        "client_id": client_id,
        "user": user,
        "start_version": start_version,
        "end_version": version,
        "seen_versions": seen_versions,
        "latencies_ms": latencies_ms,
        "gaps": gaps,
        "duplicates": duplicates,
        "snapshot_match": snapshot == server_flags,
    }


async def run_toggler(
    http: httpx.AsyncClient,
    admin_headers: Dict[str, str],
    num_changes: int,
    seed: int,
) -> List[int]:
    rng = random.Random(seed)
    produced_versions: List[int] = []

    for i in range(num_changes):
        gap = rng.uniform(0.3, 2.0)
        await asyncio.sleep(gap)

        list_res = await http.get("/api/flags", headers=admin_headers)
        list_res.raise_for_status()
        flags = list_res.json()["flags"]
        target = rng.choice(flags)

        if rng.random() < 0.5:
            body = {"rev": target["rev"], "enabled": not target["enabled"], "note": f"prop-test #{i + 1}"}
        else:
            choices = [p for p in [0, 20, 30, 50, 70, 80, 100] if p != target["rollout_pct"]]
            body = {"rev": target["rev"], "rollout_pct": rng.choice(choices), "note": f"prop-test #{i + 1}"}

        patch_res = await http.patch(f"/api/flags/{target['key']}", headers=admin_headers, json=body)
        patch_res.raise_for_status()
        produced_versions.append(patch_res.json()["version"])

    return produced_versions


async def run_test(base_url: str, num_clients: int, num_changes: int, poll_ms: int, seed: int):
    admin_headers = {"X-Admin-Key": get_admin_key()}
    client_headers = {"X-Client-Key": get_client_key()}
    poll_sec = poll_ms / 1000.0

    limits = httpx.Limits(max_connections=num_clients + 20, max_keepalive_connections=num_clients + 10)
    async with httpx.AsyncClient(base_url=base_url, timeout=10.0, limits=limits) as http:
        # start from clean seeded state
        reset_res = await http.post("/api/admin/reset", headers=admin_headers)
        reset_res.raise_for_status()
        start_version = reset_res.json()["head"]

        stop_event = asyncio.Event()
        final_head_holder = {"head": start_version}

        client_tasks = [
            asyncio.create_task(
                run_client(
                    client_id=i,
                    user=DEMO_USERS[i % len(DEMO_USERS)],
                    http=http,
                    client_headers=client_headers,
                    start_version=start_version,
                    poll_sec=poll_sec,
                    stop_event=stop_event,
                    final_head_holder=final_head_holder,
                )
            )
            for i in range(num_clients)
        ]

        # give clients one short beat to register initial snapshot
        await asyncio.sleep(0.3)

        produced_versions = await run_toggler(http, admin_headers, num_changes, seed)
        final_head_holder["head"] = produced_versions[-1] if produced_versions else start_version
        stop_event.set()

        results = await asyncio.gather(*client_tasks)

    all_latencies: List[float] = []
    total_received = 0
    total_expected = num_clients * len(produced_versions)
    missed = 0
    total_gaps = 0
    total_dups = 0
    snapshot_matches = 0

    for r in results:
        all_latencies.extend(r["latencies_ms"])
        total_received += len(r["seen_versions"])
        total_gaps += r["gaps"]
        total_dups += r["duplicates"]
        if r["seen_versions"] != produced_versions:
            missed += abs(len(produced_versions) - len(r["seen_versions"]))
        if r["snapshot_match"]:
            snapshot_matches += 1

    all_latencies.sort()
    p50 = percentile(all_latencies, 50)
    p95 = percentile(all_latencies, 95)
    max_lat = all_latencies[-1] if all_latencies else 0.0

    print(f"FlagPole Propagation Test (seed={seed}, clients={num_clients}, changes={num_changes}, poll={poll_ms}ms)")
    print("-" * 74)
    print(f"Events received : {total_received} / {total_expected}")
    print(f"Missed events   : {missed} (gaps={total_gaps}, duplicates={total_dups})")
    print(f"Final snapshots : {snapshot_matches} / {num_clients} match server")
    print(f"Latency p50     : {p50:.1f} ms")
    print(f"Latency p95     : {p95:.1f} ms")
    print(f"Latency max     : {max_lat:.1f} ms")
    print("-" * 74)

    passed = (
        max_lat < 1000.0
        and missed == 0
        and total_gaps == 0
        and total_dups == 0
        and total_received == total_expected
        and snapshot_matches == num_clients
    )
    print("RESULT:", "PASS" if passed else "FAIL")
    return 0 if passed else 1


def main():
    parser = argparse.ArgumentParser(description="Simulate concurrent polling clients and measure propagation latency")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Server base URL")
    parser.add_argument("--clients", type=int, default=100, help="Number of simulated clients")
    parser.add_argument("--changes", type=int, default=30, help="Number of flag changes")
    parser.add_argument("--poll-ms", type=int, default=500, help="Client polling interval in ms")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    args = parser.parse_args()

    code = asyncio.run(run_test(args.base_url, args.clients, args.changes, args.poll_ms, args.seed))
    sys.exit(code)


if __name__ == "__main__":
    main()
