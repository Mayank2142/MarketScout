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


def test_private_project_lifecycle_and_revision_checks(tmp_path):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    alice_key, bob_key = (accounts.issue_key(user) for user in ("alice", "bob"))
    app = create_app(tmp_path, shared=SharedConfig(ORIGIN))
    url = "/api/v1/projects"
    run_id = str(uuid4())
    run = RUNS + "/" + run_id
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(url).status_code == 401
        _login(client, alice_key)
        assert client.post(RUNS, json={"run_id": run_id, "request": REQUEST}, headers=HEADERS).status_code == 202
        assert _wait(client, run)["status"] == "complete"
        report = client.get(run + "/brief").json()
        data = {"name": "Austin", "source": "fixture", "notes": "Private"}
        assert client.post(url, json={**data, "name": " "}, headers=HEADERS).status_code == 422
        board = client.post(url, json=data, headers=HEADERS).json()
        path = url + "/" + board["id"]
        link = {"run_id": run_id, "revision": 1}
        assert client.post(path + "/runs", json=link, headers=HEADERS).json()["revision"] == 2
        ask = path + "/questions"
        studio = path + "/studio/markets/" + run_id
        cohort = client.get(studio)
        assert cohort.status_code == 200 and "no-store" in cohort.headers["cache-control"]
        assert len(cohort.json()["observations"]) == report["run_notes"]["accepted_ads"]
        question = {"run_ids": [run_id], "question": "How many postings?", "use_ai": True}
        assert client.post(ask, json=question).status_code == 403
        response = client.post(ask, json=question, headers=HEADERS)
        assert response.status_code == 200 and response.json()["fallback"]
        assert response.json()["claims"][0]["citations"][0]["reference"]["run_id"] == run_id
        assert "no-store" in response.headers["cache-control"]
        for invalid in ([], [run_id, run_id], [run_id] * 4):
            assert client.post(ask, json={**question, "run_ids": invalid}, headers=HEADERS).status_code == 422
        for invalid in (" ", "x" * 701):
            assert client.post(ask, json={**question, "question": invalid}, headers=HEADERS).status_code == 422
        missing = {**question, "run_ids": [run_id, str(uuid4())]}
        assert client.post(ask, json=missing, headers=HEADERS).status_code == 404
        assert client.patch(path, json={"revision": 2, "name": "Other"}).status_code == 403
        assert client.patch(path, json={"revision": 1, "name": "Old"}, headers=HEADERS).status_code == 409
        finding = next(f for f in report["insights"] if f["posting_ids"])
        pin = {**link, "revision": 2, "finding_id": finding["id"], "digest": "0" * 64, "pinned": True}
        assert client.post(path + "/pins", json=pin, headers=HEADERS).status_code == 409
        pin["digest"] = finding["reference"]["content_digest"]
        assert client.post(path + "/pins", json=pin, headers=HEADERS).json()["revision"] == 3
        _login(client, bob_key)
        assert client.get(url).json() == []
        assert client.get(path).status_code == 404
        assert client.get(studio).status_code == 404
        assert client.post(ask, json=question, headers=HEADERS).status_code == 404
        body = {"markets": [{"source": "fixture", "id": run_id}, {"source": "fixture", "id": str(uuid4())}]}
        for kind in ("preview", "json", "md", "print"):
            assert client.post("/api/v1/decision/" + kind, json=body, headers=HEADERS).status_code == 404
        assert client.patch(path, json={"revision": 3, "archived": True}, headers=HEADERS).status_code == 404
        other = client.post(url, json=data, headers=HEADERS).json()
        assert client.post(url + "/" + other["id"] + "/runs", json=link, headers=HEADERS).status_code == 404
    with TestClient(create_app(tmp_path, shared=SharedConfig(ORIGIN)), base_url=ORIGIN) as client:
        _login(client, alice_key)
        assert client.get(path).json()["markets"][0]["pins"] == {finding["id"]: pin["digest"]}
        for revision, archived in [(3, True), (4, False)]:
            change = {"revision": revision, "archived": archived, "name": "Updated"}
            assert client.patch(path, json=change, headers=HEADERS).json()["archived"] is archived
        target = path + "/runs/" + run_id
        assert client.request("DELETE", target, json={"revision": 5}).status_code == 403
        assert client.request("DELETE", target, json={"revision": 5}, headers=HEADERS).json()["markets"] == []
        assert client.get(studio).status_code == 404
        assert client.post(ask, json=question, headers=HEADERS).status_code == 404
        assert client.get(run + "/brief").json() == report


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
        comparison = f"/api/v1/compare?left_source=fixture&left_id={run_id}&right_source=fixture&right_id={run_id}"
        assert alice.get(comparison).status_code == 200
        assert bob.get(comparison).status_code == 404
        assert alice.get(own_path + "/signals").status_code == 200
        for suffix in ("", "/brief", "/export/json", "/evidence/pay_median", "/signals"):
            assert bob.get(own_path + suffix).status_code == 404
        for suffix, payload in (
            ("/recover", {}), ("/questions", {"question": "pay"}),
            ("/signals/review", {"key": "0" * 64, "choice": "clear"}),
            ("/cancel", {"interrupt_id": "pause"}), ("/resume", {"interrupt_id": "pause", "answers": {"a": "b"}}),
        ):
            assert bob.post(own_path + suffix, json=payload, headers=HEADERS).status_code == 404
        assert bob.post(RUNS, json=body, headers=HEADERS).status_code == 404
        assert alice.post(RUNS, json=body, headers=HEADERS).status_code == 202
        assert _wait(alice, own_path)["status"] == "complete"
        assert alice.post(SESSION + "/end", json={}, headers=HEADERS).status_code == 200
        assert alice.get(own_path + "/brief").status_code == 401


def test_revoke_during_answer_blocks_delivery_and_every_subsequent_read(tmp_path, monkeypatch):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("reader")
    app = create_app(tmp_path, shared=SharedConfig(ORIGIN))
    ident = str(uuid4())
    path = RUNS + "/" + ident
    with TestClient(app, base_url=ORIGIN) as web:
        _login(web, key)
        assert web.post(RUNS, json={"request": REQUEST, "run_id": ident}, headers=HEADERS).status_code == 202
        assert _wait(web, path)["status"] == "complete"
        assert web.get(path + "/brief").headers["cache-control"] == "no-store"
        assistant = app.state.scout.assistant
        original = assistant.answer

        def revoke(*args, **kwargs):
            answer = original(*args, **kwargs)
            accounts.revoke_account("reader")
            return answer

        monkeypatch.setattr(assistant, "answer", revoke)
        response = web.post(path + "/questions", json={"question": "Pay"}, headers=HEADERS)
        assert response.status_code == 401 and "finding_ids" not in response.text
        compare = f"/api/v1/compare?left_source=fixture&left_id={ident}&right_source=fixture&right_id={ident}"
        for url in (LIBRARY, LIBRARY + "?view=needs_input", compare, path, path + "/brief",
                    path + "/export/md", path + "/export/json", path + "/evidence/pay_median", path + "/signals"):
            assert web.get(url).status_code == 401


def test_preferences_survive_restart_are_isolated_and_pin_each_run(tmp_path):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key_a, key_b = (accounts.issue_key(user) for user in ("alice", "bob"))
    config = SharedConfig(ORIGIN)
    preferences = "/api/v1/settings/preferences"

    def submit(client, request=REQUEST, **options):
        run_id = str(uuid4())
        assert client.post(RUNS, json={
            "run_id": run_id, "request": request, **options,
        }, headers=HEADERS).status_code == 202
        return RUNS + "/" + run_id

    def save(client, currency):
        response = client.post(preferences, json={"preferred_currency": currency}, headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["preferred_currency"] == currency

    app = create_app(tmp_path, shared=config)
    with TestClient(app, base_url=ORIGIN) as alice, closing(TestClient(app, base_url=ORIGIN)) as bob:
        assert alice.get(preferences).status_code == 401
        _login(alice, key_a)
        _login(bob, key_b)
        assert alice.post(preferences, json={"preferred_currency": "XXX"}, headers=HEADERS).status_code == 422
        save(alice, "GBP")
        assert bob.get(preferences).json()["preferred_currency"] is None
        save(bob, "INR")
        paused_path = submit(alice, review_search_plan=True)
        paused = _wait(alice, paused_path)
        assert paused["pending_plan"]["scope"]["currency"] == "GBP"
        assert bob.post(paused_path + "/plan", json={
            "interrupt_id": paused["interrupt_id"], "plan": {"action": "approve"},
        }, headers=HEADERS).status_code == 404
        save(alice, "CAD")

    app = create_app(tmp_path, shared=config)
    with TestClient(app, base_url=ORIGIN) as alice, closing(TestClient(app, base_url=ORIGIN)) as bob:
        _login(alice, key_a)
        _login(bob, key_b)
        assert alice.get(preferences).json()["preferred_currency"] == "CAD"
        assert bob.get(preferences).json()["preferred_currency"] == "INR"
        assert alice.post(paused_path + "/plan", json={
            "interrupt_id": paused["interrupt_id"], "plan": {"action": "approve"},
        }, headers=HEADERS).status_code == 202
        assert _wait(alice, paused_path)["scope"]["currency"] == "GBP"
        before = alice.get(paused_path + "/brief").json()
        assert before["run_notes"]["currency_source"] == "preference"
        automatic_path = submit(alice, REQUEST + ", prefer GBP market experience")
        assert _wait(alice, automatic_path)["scope"]["currency"] == "CAD"
        explicit_path = submit(alice, REQUEST + ", USD")
        assert _wait(alice, explicit_path)["scope"]["currency"] == "USD"
        assert alice.get(explicit_path + "/brief").json()["run_notes"]["currency_source"] == "request"
        assert alice.get(preferences).json()["preferred_currency"] == "CAD"
        save(alice, None)
        cleared_path = submit(alice)
        assert _wait(alice, cleared_path)["scope"]["currency"] is None
        assert alice.get(paused_path + "/brief").json() == before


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


def test_pre_checkpoint_admission_and_quota_are_atomic_and_recoverable_by_owner(tmp_path, monkeypatch):
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("operator")
    other_key = accounts.issue_key("other")
    shared = SharedConfig(ORIGIN, runs_per_day=1)
    run_id = str(uuid4())
    request = {"run_id": run_id, "request": "Engineer, Texas"}
    path = RUNS + "/" + run_id

    def cannot_dispatch(*_):
        raise RuntimeError("Worker exited before dispatch")

    with TestClient(create_app(tmp_path, shared=shared), base_url=ORIGIN) as first:
        _login(first, key)
        monkeypatch.setattr(first.app.state.scout._executor, "submit", cannot_dispatch)
        assert first.post(RUNS, json=request, headers=HEADERS).status_code == 202
        assert accounts.owner_of("fixture", run_id) == "operator"
        token = first.cookies[SESSION_COOKIE]
        with accounts.connect() as db:
            assert db.execute("SELECT used FROM daily_usage WHERE category='run'").fetchall() == [(1,)]
            assert db.execute("SELECT run_id FROM pending_actions").fetchall() == [(run_id,)]

    app = create_app(tmp_path, shared=shared)
    with TestClient(app, base_url=ORIGIN) as owner, closing(TestClient(app, base_url=ORIGIN)) as other:
        owner.cookies.set(SESSION_COOKIE, token)
        _login(other, other_key)
        assert owner.get(path).json()["activity"]["state"] in {"queued", "running", "waiting_input"}
        assert other.get(path).status_code == 404
        assert other.post(path + "/recover", json={}, headers=HEADERS).status_code == 404
        response = owner.post(RUNS, json={**request, "run_id": str(uuid4())}, headers=HEADERS)
        assert response.status_code == 429
        assert owner.post(path + "/recover", json={}, headers=HEADERS).status_code == 202
        assert _wait(owner, path)["status"] == "waiting_input"
        paused = LIBRARY + "?view=needs_input"
        assert [item["run_id"] for item in owner.get(paused).json()["items"]] == [run_id]
        assert other.get(paused).json()["items"] == []


def test_workspace_provider_caps_cover_runs_and_questions_across_restarts(tmp_path):
    accounts = Accounts(tmp_path / "accounts.db")
    accounts.issue_key("alice")
    accounts.issue_key("bob")
    config = SharedConfig(ORIGIN, jobs_calls_per_day=1, model_calls_per_day=2)
    path = tmp_path / "evidence.db"
    store = EvidenceStore(path, reserve_outbound=lambda service: accounts.reserve_provider_call(service, config))
    for run in ("a", "b"):
        store.start(run, {})

    assert store.begin_call("a", "jobs:0", "jobs", 4)
    assert not store.begin_call("a", "jobs:0", "jobs", 4)
    assert not store.begin_call("b", "jobs:0", "jobs", 4)
    assert store.usage("b")["jobs_calls"] == 0
    assert store.begin_call("b", "model:0", "model", 4)
    assert accounts.reserve_question("alice", 2, workspace_model_cap=config.model_calls_per_day)

    restarted = Accounts(accounts.path)
    assert not restarted.reserve_question("bob", 2, workspace_model_cap=config.model_calls_per_day)
    store = EvidenceStore(path, reserve_outbound=lambda service: restarted.reserve_provider_call(service, config))
    assert not store.begin_call("a", "model:0", "model", 4)
    with restarted.connect() as db:
        assert db.execute("SELECT service,used FROM workspace_provider_usage ORDER BY service").fetchall() == [
            ("jobs", 1), ("model", 2),
        ]
        assert db.execute("SELECT account,used FROM daily_usage WHERE category='ai_question'").fetchall() == [
            ("alice", 1),
        ]
