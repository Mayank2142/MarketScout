from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.evidence import EvidenceStore
from scout.shared import SESSION_COOKIE, Accounts, SharedConfig, SharedError

ORIGIN = "https://scout.test"
HEADERS = {"X-Scout-Request": "1", "Origin": ORIGIN}
RUNS = "/api/v1/fixture/runs"
LIBRARY = "/api/v1/fixture/library"
SESSION = "/api/v1/session"
REQUEST = "Data Analyst, Austin, Texas"


def _login(client, key):
    response = client.post(SESSION, json={"access_key": key}, headers=HEADERS)
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert all(attr in cookie for attr in (SESSION_COOKIE + "=", "Secure", "HttpOnly", "SameSite=strict"))
    return response.json()["user"]


def _wait(client, path):
    deadline = monotonic() + 15
    while monotonic() < deadline:
        response = client.get(path)
        assert response.status_code == 200, response.text
        view = response.json()
        if not view["activity"]["active"]:
            return view["run"]
        sleep(0.025)
    pytest.fail("The fixture run did not finish")


def test_shared_accounts_isolate_runs_and_disable_live_access_by_default(tmp_path):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key_a, key_b = (accounts.issue_key(user) for user in ("alice", "bob"))
    app = create_app(tmp_path, shared=SharedConfig(ORIGIN, runs_per_day=1))
    run_id = str(uuid4())
    own_path = RUNS + "/" + run_id
    body = {"run_id": run_id, "request": REQUEST}
    with TestClient(app, base_url=ORIGIN) as alice, closing(TestClient(app, base_url=ORIGIN)) as bob:
        assert alice.get(SESSION).json() == {"shared": True, "user": None}
        assert alice.get(LIBRARY).status_code == 401
        assert alice.get(own_path + "/brief").status_code == 401
        assert alice.post(SESSION, json={"access_key": key_a}, headers={"X-Scout-Request": "1"}).status_code == 403
        assert _login(alice, key_a) == "alice"
        assert _login(bob, key_b) == "bob"
        assert not alice.get("/api/v1/settings").json()["live_configured"]
        assert alice.post(RUNS.replace("fixture", "live"), json=body, headers=HEADERS).status_code == 403
        assert alice.post(RUNS, json=body, headers=HEADERS).status_code == 202
        assert _wait(alice, own_path)["status"] == "complete"
        assert alice.get(own_path + "/brief").status_code == 200
        assert alice.get(own_path + "/evidence/pay_median").status_code == 200
        assert alice.get(own_path + "/export/md").status_code == 200
        assert alice.post(own_path + "/questions", json={"question": "pay"}, headers=HEADERS).status_code == 200
        assert [item["run_id"] for item in alice.get(LIBRARY).json()["items"]] == [run_id]
        assert bob.get(LIBRARY).json()["items"] == []
        for suffix in ("", "/brief", "/export/json", "/evidence/pay_median"):
            assert bob.get(own_path + suffix).status_code == 404
        for suffix, payload in (
            ("/recover", {}), ("/questions", {"question": "pay"}),
            ("/cancel", {"interrupt_id": "pause"}), ("/resume", {"interrupt_id": "pause", "answers": {"a": "b"}}),
        ):
            assert bob.post(own_path + suffix, json=payload, headers=HEADERS).status_code == 404
        assert bob.post(RUNS, json=body, headers=HEADERS).status_code == 404
        assert alice.post(RUNS, json=body, headers=HEADERS).status_code == 202
        assert _wait(alice, own_path)["status"] == "complete"
        assert alice.post(SESSION + "/end", json={}, headers=HEADERS).status_code == 200
        assert alice.get(own_path + "/brief").status_code == 401


def test_shared_quota_and_session_revocation_survive_restart(tmp_path):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("operator")
    shared = SharedConfig(ORIGIN, runs_per_day=1, ai_questions_per_day=1)
    run_id = str(uuid4())
    with TestClient(create_app(tmp_path, shared=shared), base_url=ORIGIN) as first:
        _login(first, key)
        assert first.post(RUNS, json={"run_id": run_id, "request": REQUEST}, headers=HEADERS).status_code == 202
        assert _wait(first, RUNS + "/" + run_id)["brief_available"]
        token = first.cookies[SESSION_COOKIE]
        assert accounts.reserve_question("operator", 1)
    with TestClient(create_app(tmp_path, shared=shared), base_url=ORIGIN) as restarted:
        restarted.cookies.set(SESSION_COOKIE, token)
        assert restarted.get(SESSION).json()["user"] == "operator"
        rejected = restarted.post(RUNS, json={"run_id": str(uuid4()), "request": REQUEST}, headers=HEADERS)
        assert rejected.status_code == 429
        assert rejected.json()["error"]["code"] == "daily_run_limit"
        assert not Accounts(accounts.path).reserve_question("operator", 1)
        replacement = accounts.issue_key("operator", rotate=True)
        assert restarted.get(RUNS + "/" + run_id + "/brief").status_code == 401
        assert restarted.post(SESSION, json={"access_key": key}, headers=HEADERS).status_code == 401
        assert _login(restarted, replacement) == "operator"
        assert restarted.get(RUNS + "/" + run_id + "/brief").status_code == 200
        accounts.revoke_account("operator")
        assert restarted.get(LIBRARY).status_code == 401


def test_shared_admission_is_atomic_across_connections(tmp_path):
    accounts = Accounts(tmp_path / "accounts.db")
    accounts.issue_key("operator")
    shared = SharedConfig(ORIGIN, runs_per_day=2, live_runs_per_day=1)
    order = Barrier(2)

    def claim():
        order.wait(timeout=5)
        try:
            accounts.claim_run("operator", "live", str(uuid4()), "request", shared, evidence_exists=False)
        except SharedError as error:
            return str(error)
        return "ok"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = sorted(future.result() for future in (pool.submit(claim), pool.submit(claim)))
    assert outcomes == ["daily_live_limit", "ok"]
    with accounts.connect() as db:
        assert db.execute("SELECT category,used FROM daily_usage ORDER BY category").fetchall() == [
            ("live_run", 1), ("run", 1),
        ]


def test_shared_origin_and_namespace_keep_local_data_private(tmp_path):
    base = tmp_path / "search-fixtures"
    store = EvidenceStore(base / "evidence.db")
    run_id = str(uuid4())
    store.start(run_id, {})
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("operator")
    app = create_app(tmp_path, shared=SharedConfig(ORIGIN))
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get("http://scout.test" + SESSION).status_code == 403
        assert client.get("https://other.test" + SESSION).status_code == 400
        _login(client, key)
        assert client.get(RUNS + "/" + run_id).status_code == 404
        assert client.get(LIBRARY).json() == {"items": [], "next_cursor": None}
