import pytest
from fastapi.testclient import TestClient

from app.db import reset_db
from app.main import app

ADMIN_HEADERS = {"X-Admin-Key": "test_admin_secret"}
CLIENT_HEADERS = {"X-Client-Key": "test_client_public"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    db_file = str(tmp_path / "api_test.db")
    monkeypatch.setenv("FLAGPOLE_DB", db_file)
    monkeypatch.setenv("ADMIN_KEY", "test_admin_secret")
    monkeypatch.setenv("CLIENT_KEY", "test_client_public")
    reset_db(db_file)
    with TestClient(app) as tc:
        yield tc


def test_health_is_open(client):
    res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["flags"] == 5
    assert body["head"] == 7


def test_auth_checks(client):
    assert client.get("/api/flags").status_code == 401
    assert client.get("/api/flags", headers={"X-Client-Key": "wrong"}).status_code == 403
    assert client.get("/api/flags", headers=CLIENT_HEADERS).status_code == 200

    # client key cannot hit admin endpoints
    res = client.post("/api/flags", headers=CLIENT_HEADERS, json={"key": "gift_wrap"})
    assert res.status_code == 403
    assert res.json()["error"] == "forbidden"


def test_create_validation_and_duplicate(client):
    bad1 = client.post("/api/flags", headers=ADMIN_HEADERS, json={"key": "New-Checkout"})
    assert bad1.status_code == 400
    assert bad1.json()["error"] == "invalid_key"

    bad2 = client.post("/api/flags", headers=ADMIN_HEADERS, json={"key": "nc"})
    assert bad2.status_code == 400
    assert bad2.json()["error"] == "invalid_key"

    ok = client.post(
        "/api/flags",
        headers=ADMIN_HEADERS,
        json={"key": "gift_wrap", "description": "Gift wrapping at checkout"},
    )
    assert ok.status_code == 201
    assert ok.json()["enabled"] is False
    assert ok.json()["rollout_pct"] == 100
    assert ok.json()["version"] == 8

    dup = client.post("/api/flags", headers=ADMIN_HEADERS, json={"key": "gift_wrap"})
    assert dup.status_code == 409
    assert dup.json()["error"] == "flag_exists"


def test_patch_errors_and_stale_rev(client):
    bad_pct = client.patch(
        "/api/flags/new_checkout",
        headers=ADMIN_HEADERS,
        json={"rev": 1, "rollout_pct": 120},
    )
    assert bad_pct.status_code == 400
    assert bad_pct.json()["error"] == "out_of_range"

    no_change = client.patch(
        "/api/flags/new_checkout",
        headers=ADMIN_HEADERS,
        json={"rev": 1, "rollout_pct": 50},
    )
    assert no_change.status_code == 400
    assert no_change.json()["error"] == "nothing_to_change"

    first = client.patch(
        "/api/flags/new_checkout",
        headers=ADMIN_HEADERS,
        json={"rev": 1, "rollout_pct": 70, "note": "Raising to 70%"},
    )
    assert first.status_code == 200
    assert first.json()["rev"] == 2
    assert first.json()["version"] == 8

    second = client.patch(
        "/api/flags/new_checkout",
        headers=ADMIN_HEADERS,
        json={"rev": 1, "enabled": False},
    )
    assert second.status_code == 409
    assert second.json()["error"] == "stale_rev"
    assert second.json()["current"]["rollout_pct"] == 70


def test_evaluate_and_changes_endpoints(client):
    ev = client.get("/api/evaluate?user=farah", headers=CLIENT_HEADERS)
    assert ev.status_code == 200
    data = ev.json()
    assert data["flags"]["new_checkout"] is True
    assert data["reasons"]["new_checkout"] == "rollout: bucket 17 < 50"

    unknown = client.get("/api/evaluate?user=ghost", headers=CLIENT_HEADERS)
    assert unknown.status_code == 404
    assert unknown.json()["error"] == "unknown_user"

    # since > head -> 409 reset_required
    ahead = client.get("/api/changes?since=99", headers=CLIENT_HEADERS)
    assert ahead.status_code == 409
    assert ahead.json()["error"] == "reset_required"

    # negative since -> 400 bad_since
    neg = client.get("/api/changes?since=-1", headers=CLIENT_HEADERS)
    assert neg.status_code == 400
    assert neg.json()["error"] == "bad_since"

    # make 3 changes and verify since returns them in order
    client.patch("/api/flags/new_checkout", headers=ADMIN_HEADERS, json={"rev": 1, "rollout_pct": 70})
    client.patch("/api/flags/chat_support", headers=ADMIN_HEADERS, json={"rev": 1, "enabled": False})
    client.patch("/api/flags/chat_support", headers=ADMIN_HEADERS, json={"rev": 2, "enabled": True})

    delta = client.get("/api/changes?since=7", headers=CLIENT_HEADERS).json()
    assert delta["head"] == 10
    assert [e["version"] for e in delta["events"]] == [8, 9, 10]


def test_archive_and_reset(client):
    arch = client.post("/api/flags/promo_banner/archive", headers=ADMIN_HEADERS, json={"note": "done"})
    assert arch.status_code == 200
    assert arch.json()["archived"] is True

    again = client.post("/api/flags/promo_banner/archive", headers=ADMIN_HEADERS, json={})
    assert again.status_code == 409
    assert again.json()["error"] == "already_archived"

    # cannot recreate an archived key
    recreate = client.post("/api/flags", headers=ADMIN_HEADERS, json={"key": "promo_banner"})
    assert recreate.status_code == 409
    assert recreate.json()["error"] == "flag_exists"

    rst = client.post("/api/admin/reset", headers=ADMIN_HEADERS)
    assert rst.status_code == 200
    assert rst.json() == {"reset": True, "head": 7}
