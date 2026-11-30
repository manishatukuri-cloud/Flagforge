import hashlib
import pytest
from app.evaluate import Flag, bucket, evaluate

EXPECTED_BUCKETS = [
    ("asha", "e1c6562d", 89),
    ("ben", "c4bdf38c", 88),
    ("chen", "9f3a6422", 66),
    ("dev", "458b473c", 44),
    ("ela", "a2252e92", 46),
    ("farah", "a8c7d77d", 17),
    ("gopi", "dcb73548", 48),
    ("hina", "d2018b43", 47),
    ("isha", "3e7548d1", 45),
    ("jay", "78865f59", 53),
]


@pytest.mark.parametrize("user,expected_hex,expected_bucket", EXPECTED_BUCKETS)
def test_bucket_worked_table(user, expected_hex, expected_bucket):
    digest = hashlib.md5(f"new_checkout:{user}".encode("utf-8")).hexdigest()[:8]
    assert digest == expected_hex
    assert bucket("new_checkout", user) == expected_bucket
    # stable on repeated calls
    assert bucket("new_checkout", user) == expected_bucket


def test_rollout_monotonicity():
    users = [u for u, _, _ in EXPECTED_BUCKETS]

    def active_users(pct):
        flag = Flag(key="new_checkout", enabled=True, rollout_pct=pct)
        return {u for u in users if evaluate(flag, u)[0]}

    at_30 = active_users(30)
    at_50 = active_users(50)
    at_70 = active_users(70)
    at_100 = active_users(100)

    assert at_30 == {"farah"}
    assert len(at_50) == 6
    assert len(at_70) == 8
    assert len(at_100) == 10

    assert at_30.issubset(at_50)
    assert at_50.issubset(at_70)
    assert at_70.issubset(at_100)
    assert at_70 - at_50 == {"chen", "jay"}


def test_synthetic_10k_distribution():
    in_30 = sum(1 for i in range(10000) if bucket("new_checkout", f"user{i}") < 30)
    in_50 = sum(1 for i in range(10000) if bucket("new_checkout", f"user{i}") < 50)
    assert in_30 == 3001
    assert in_50 == 5015


def test_exact_boundary_is_out():
    # farah has bucket 17 for new_checkout
    flag = Flag(key="new_checkout", enabled=True, rollout_pct=17)
    val, reason = evaluate(flag, "farah")
    assert val is False
    assert reason == "rollout: bucket 17 >= 17"


def test_evaluation_order_cases():
    overrides = {"asha": True, "dev": False}
    f_50 = Flag(key="new_checkout", enabled=True, rollout_pct=50)
    f_off = Flag(key="new_checkout", enabled=False, rollout_pct=50)
    f_arch = Flag(key="new_checkout", enabled=True, rollout_pct=50, archived=True)
    f_zero = Flag(key="new_checkout", enabled=True, rollout_pct=0)

    # Case 1
    assert evaluate(f_50, "farah", overrides) == (True, "rollout: bucket 17 < 50")
    # Case 2
    assert evaluate(f_50, "jay", overrides) == (False, "rollout: bucket 53 >= 50")
    # Case 3
    assert evaluate(f_50, "asha", overrides) == (True, "override")
    # Case 4
    assert evaluate(f_50, "dev", overrides) == (False, "override")
    # Case 5: kill switch beats override
    assert evaluate(f_off, "asha", overrides) == (False, "off")
    # Case 6
    assert evaluate(f_off, "farah", overrides) == (False, "off")
    # Case 7: archived -> unknown flag
    assert evaluate(f_arch, "farah", overrides) == (False, "unknown flag")
    assert evaluate(None, "farah", overrides) == (False, "unknown flag")
    # Case 8: rollout 0 with override true
    assert evaluate(f_zero, "asha", overrides) == (True, "override")
    # Case 9: rollout 0 without override
    assert evaluate(f_zero, "farah", overrides) == (False, "rollout: bucket 17 >= 0")
