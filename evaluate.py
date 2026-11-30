import hashlib
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


@dataclass
class Flag:
    key: str
    enabled: bool
    rollout_pct: int = 100
    archived: bool = False


def bucket(flag_key: str, user_id: str) -> int:
    digest = hashlib.md5(f"{flag_key}:{user_id}".encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 100


def evaluate(
    flag: Optional[Flag],
    user_id: str,
    overrides: Optional[Dict[str, bool]] = None,
) -> Tuple[bool, str]:
    if flag is None or flag.archived:
        return False, "unknown flag"

    # kill switch overrides everything else
    if not flag.enabled:
        return False, "off"

    if overrides and user_id in overrides:
        return bool(overrides[user_id]), "override"

    b = bucket(flag.key, user_id)
    if b < flag.rollout_pct:
        return True, f"rollout: bucket {b} < {flag.rollout_pct}"
    return False, f"rollout: bucket {b} >= {flag.rollout_pct}"
