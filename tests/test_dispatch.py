from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.run_journal import RunAction, RunJournal
from scout.service import RunService, ServiceError
from scout.shared import Accounts, SharedConfig, SharedError

BASE = "http://127.0.0.1"
PROJECT = "/api/v1/fixture"
HEADERS = {"X-Scout-Request": "1", "Origin": BASE}
ACTION = RunAction("start", {"request": "Data Analyst, Austin, Texas"})


def task(user):
    return ("fixture", user + str(uuid4())), ACTION, None


def test_queue_limits_replays_and_fair_rotation(tmp_path):
    journal = RunJournal(tmp_path / "web.db")
    work = []
    for user in ["amy"]*3 + ["bob"]*3 + ["cara"]*3 + ["dave"]:
        entry = task(user)
        work.append(entry)
        journal.accept([entry], user)
    journal.accept([work[0]], "amy")
    with pytest.raises(ServiceError, match="conflicting_request"):
        journal.accept([(work[0][0], RunAction("start", {"request": "Elsewhere"}), None)], "amy")
    for owner in ["amy", "eric"]:
        with pytest.raises(SharedError, match="queue_full"):
            journal.accept([(task(owner)[0], ACTION, lambda _: pytest.fail("charged rejected run"))], owner)
    for i in (0, 3, 6, 9, 1):
        claim = journal.claim("fixture")
        assert claim.key == work[i][0]
        journal.finish(claim, "complete", None)


def test_parked_recovery_cannot_skip_capacity_limit(tmp_path):
    journal = RunJournal(tmp_path / "web.db")
    entry = task("alice")
    journal.accept([entry], "alice")
    journal.finish(journal.claim("fixture"), "failed", "live_unavailable", parked=True)
    for _ in range(3):
        journal.accept([task("alice")], "alice")
    retry = [(entry[0], RunAction("recover", {}), None)]
    with pytest.raises(SharedError, match="queue_full"):
        journal.accept(retry, "alice")
    assert journal.row(entry[0])["state"] == "failed"
    journal.finish(journal.claim("fixture"), "complete", None)
    journal.accept(retry, "alice")
    assert journal.pending(entry[0]) == ACTION


def test_restart_does_not_replay_a_charge_missing_its_evidence(tmp_path):
    journal = RunJournal(tmp_path / "web.db")
    key = ("fixture", str(uuid4()))
    journal.accept([(key, ACTION, None)], "@local")
    assert journal.reserve(journal.claim("fixture"), "jobs")
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        path = PROJECT + "/runs/" + key[1]
        deadline = monotonic() + 10
        while (activity := web.get(path).json()["activity"])["active"]:
            assert monotonic() < deadline
            sleep(0.02)
        assert activity["uncertain_calls"] == 1
        assert activity["error_code"] == "uncertain_provider_call"
        assert web.post(path + "/recover", headers=HEADERS, json={}).status_code == 409
        assert journal.row(key)["jobs"] == 1


def test_priority_has_starvation_limit_and_cancel_releases_capacity(tmp_path):
    journal = RunJournal(tmp_path / "web.db")
    regular = task("alice")
    journal.accept([regular], "alice")
    for user in ("bob", "cara", "dave"):
        journal.accept([(task(user)[0], RunAction("resume", {"interrupt_id": user}), None)], user)
    for operation in ("resume", "resume", "start"):
        claim = journal.claim("fixture")
        assert claim.action.operation == operation
        journal.finish(claim, "waiting_input", None)
    other = task("other")
    journal.accept([other], "other")
    journal.stop(other[0])
    assert journal.pending(other[0]) is None
    assert journal.row(other[0])["state"] == "cancelled"


def test_restart_fences_old_owner_and_charges_shared_allowance_once(tmp_path):
    db = tmp_path / "web.db"
    config = SharedConfig("https://example.test", allow_live=True, jobs_calls_per_day=1)
    accounts = Accounts(db)
    accounts.issue_key("alice")
    first = RunJournal(db, config)
    key = ("live", str(uuid4()))
    first.accept([(key, ACTION, None)], "alice")
    stale = first.claim("live")
    assert first.reserve(stale, "jobs")
    successor = RunJournal(db, config)
    new = successor.claim("live")
    assert new.replay and new.fence > stale.fence
    with pytest.raises(ServiceError, match="lease_lost"):
        first.finish(stale, "complete", None)
    with pytest.raises(ServiceError, match="lease_lost"):
        first.reserve(stale, "model")
    assert not successor.reserve(new, "jobs")
    (tmp_path / "STOP_LIVE").touch()
    with pytest.raises(ServiceError, match="live_disabled"):
        successor.reserve(new, "model")
    successor.finish(new, "failed", "uncertain_provider_call", 1)
    assert successor.row(key)["uncertain"] == 1


def test_breaker_is_per_source_and_has_cooldown(tmp_path, monkeypatch):
    journal = RunJournal(tmp_path / "web.db")
    for _ in range(3):
        journal.accept([task("a")], "a")
        journal.finish(journal.claim("fixture"), "failed", "jobs_unavailable")
    with pytest.raises(SharedError, match="source_cooling_down"):
        journal.accept([task("b")], "b")
    journal.accept([(("live", "one"), ACTION, None)], "a")
    assert journal.claim("live")
    monkeypatch.setattr("scout.run_journal.time", lambda: 9999999999)
    journal.accept([task("b")], "b")
    assert journal.claim("fixture")


def test_three_cities_are_exact_reviewed_scopes_and_key_is_stable(tmp_path):
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        route = PROJECT + "/batches"
        body = {"role": "Data Analyst", "cities": ["Bangalore", "Pune", "Mumbai"], "batch_id": str(uuid4())}

        def post(path, data):
            return web.post(path, headers=HEADERS, json=data)

        assert post(route + "/preview", {**body, "cities": ["Bangalore", "Bengaluru"]}).status_code == 422
        preview = post(route + "/preview", body).json()
        assert preview["per_city"] == {"jobs": 6, "model": 10}
        assert web.get(PROJECT + "/queue").json()["batches"] == []
        data = {**body, "approved": True, "digest": preview["digest"]}
        assert post(route, {**data, "approved": False}).status_code == 422
        assert post(route, {**data, "days": 19}).status_code == 422
        response = post(route, data)
        assert response.status_code == 202, response.text
        assert post(route, data).json() == response.json()
        other = {**body, "days": 14}
        digest = post(route + "/preview", other).json()["digest"]
        assert post(route, {**other, "approved": True, "digest": digest}).status_code == 409
        assert len(set(response.json()["runs"])) == 3
        end = monotonic()+60
        while monotonic() < end:
            batch = web.get(PROJECT + "/queue").json()["batches"][0]
            if all(c["state"] not in ("queued", "running") for c in batch["children"]):
                break
            sleep(0.1)
        for city, child in zip(["Bengaluru", "Pune", "Mumbai"], batch["children"], strict=True):
            assert child["state"] in ("partial", "complete"), child
            assert child["jobs"] <= 6 and child["model"] <= 10
            brief = web.get(PROJECT + "/runs/" + child["id"] + "/brief").json()
            assert brief["scope"]["location"] == city
            assert brief["run_notes"]["search_plan"]["approved"] == child["plan"]
        assert post(route, data).json() == response.json()


def test_batch_rolls_back_ownership_and_quota_on_late_rejection(tmp_path):
    origin = "https://example.test"
    headers = {**HEADERS, "Origin": origin}
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    key = accounts.issue_key("tester")
    config = SharedConfig(origin, runs_per_day=1)
    with TestClient(create_app(tmp_path, shared=config), base_url=origin) as web:
        assert web.post("/api/v1/session", headers=headers, json={"access_key": key}).status_code == 200
        body = {"batch_id": str(uuid4()), "role": "Data Analyst", "cities": ["Pune", "Mumbai"]}
        route = PROJECT + "/batches"
        digest = web.post(route + "/preview", headers=headers, json=body).json()["digest"]
        response = web.post(route, headers=headers, json={**body, "digest": digest, "approved": True})
        assert response.status_code == 429
        with accounts.connect() as db:
            for table in ("owned_runs", "daily_usage", "batches", "pending_actions", "dispatch"):
                assert db.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_running_stop_and_queued_stop_are_durable(tmp_path, monkeypatch):
    entered, release = Event(), Event()
    original = RunService.start

    def slow(service, *args, **kwargs):
        entered.set()
        assert release.wait(15)
        return original(service, *args, **kwargs)

    monkeypatch.setattr(RunService, "start", slow)
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        paths = []
        try:
            for _ in range(2):
                ident = str(uuid4())
                paths.append(PROJECT + "/runs/" + ident)
                assert web.post(PROJECT + "/runs", json={"run_id": ident, **ACTION.payload},
                                headers=HEADERS).status_code == 202
                assert entered.wait(10)
            for path in paths:
                assert web.post(path + "/stop", headers=HEADERS, json={}).status_code == 202
            assert web.get(paths[0]).json()["activity"]["state"] == "cancelling"
        finally:
            release.set()
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        for path in paths:
            assert web.get(path).json()["run"]["status"] == "cancelled"
            assert web.post(path + "/recover", headers=HEADERS, json={}).status_code == 409
