import pytest
from app.db import get_conn, reset_db
from app.flags import (
    FlagError,
    archive_flag,
    create_flag,
    delete_override,
    evaluate_for_user,
    get_changes,
    get_head,
    set_override,
    update_flag,
)


@pytest.fixture()
def conn(tmp_path):
    db_file = str(tmp_path / "test_flags.db")
    reset_db(db_file)
    c = get_conn(db_file)
    try:
        yield c
    finally:
        c.close()


def test_seed_starts_at_version_7(conn):
    assert get_head(conn) == 7
    changes = get_changes(conn, since=0)
    assert len(changes["events"]) == 7
    assert [e["version"] for e in changes["events"]] == [1, 2, 3, 4, 5, 6, 7]


def test_create_and_contiguous_30_changes(conn):
    created = create_flag(conn, "gift_wrap", "Optional gift wrapping")
    assert created["enabled"] is False
    assert created["rollout_pct"] == 100
    assert created["rev"] == 1
    assert created["version"] == 8

    rev = created["rev"]
    enabled = False
    for i in range(30):
        enabled = not enabled
        res = update_flag(conn, "gift_wrap", rev=rev, enabled=enabled, note=f"step {i}")
        rev = res["rev"]

    head = get_head(conn)
    assert head == 38
    all_events = get_changes(conn, since=0)["events"]
    assert [e["version"] for e in all_events] == list(range(1, head + 1))


def test_optimistic_concurrency_stale_rev(conn):
    first = update_flag(conn, "new_checkout", rev=1, rollout_pct=70)
    assert first["rev"] == 2

    with pytest.raises(FlagError) as exc:
        update_flag(conn, "new_checkout", rev=1, enabled=False)
    assert exc.value.status_code == 409
    assert exc.value.error == "stale_rev"
    assert exc.value.extra["current"]["rev"] == 2
    assert exc.value.extra["current"]["rollout_pct"] == 70


def test_archive_removes_from_evaluate_and_keeps_history(conn):
    res = archive_flag(conn, "promo_banner", note="Sale ended")
    assert res["archived"] is True

    eval_data = evaluate_for_user(conn, "farah")
    assert "promo_banner" not in eval_data["flags"]

    changes = get_changes(conn, since=0, flag_key="promo_banner")["events"]
    assert changes[-1]["field"] == "archived"


def test_overrides_and_evaluate(conn):
    # seeded overrides: asha=True, dev=False on new_checkout (50%)
    assert evaluate_for_user(conn, "asha")["flags"]["new_checkout"] is True
    assert evaluate_for_user(conn, "asha")["reasons"]["new_checkout"] == "override"
    assert evaluate_for_user(conn, "dev")["flags"]["new_checkout"] is False

    delete_override(conn, "new_checkout", "asha")
    assert evaluate_for_user(conn, "asha")["flags"]["new_checkout"] is False
    assert evaluate_for_user(conn, "asha")["reasons"]["new_checkout"] == "rollout: bucket 89 >= 50"

    set_override(conn, "new_checkout", "jay", True)
    assert evaluate_for_user(conn, "jay")["flags"]["new_checkout"] is True
