from datetime import UTC, datetime, timedelta
from time import monotonic, sleep
from uuid import uuid4

from fastapi.testclient import TestClient

from scout.api import create_app
from scout.compare import compare_briefs
from scout.shared import Accounts, SharedConfig
from scout.trends import Capture, capture, signature, strategy, timeline

BASE = "http://127.0.0.1"
API = "/api/v1/"
WATCH = API + "watches"
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def post(web, path, body, method="POST"):
    return web.request(method, path, headers={"Origin": str(web.base_url).rstrip("/"), "X-Scout-Request": "1"},
                       json=body)


def search(web, city="Pune"):
    run = str(uuid4())
    path = API + "fixture/runs"
    response = post(web, path, {"request": f"Data Analyst, {city}, India, INR", "run_id": run})
    assert response.status_code == 202
    wait(web, run)
    return {"source": "fixture", "run_id": run}


def wait(web, run):
    deadline = monotonic() + 30
    while (result := web.get(API + "fixture/runs/" + run).json())["activity"]["active"]:
        assert monotonic() < deadline
        sleep(.05)
    assert result["run"]["status"] == "complete", result


def history(day, **updates):
    values = {"time": NOW + timedelta(days=day), "run": str(day), "reason": None,
              "start": NOW + timedelta(days=day-30), "size": 20, "pay": 10, "snippets": 20,
              "ids": {str(i): str(i) for i in range(20)}, "skills": {"Python": 11}}
    return Capture(**{**values, **updates})


def test_observed_history_with_missing_week_reposts_and_failed_search():
    newer = {**{str(i): str(i) for i in range(18)}, "abc": "19", "def": "21"}
    rows = [history(0), history(7, pay=16, median=50000), history(14, ids=newer),
            history(14, run="repeat"), Capture(NOW + timedelta(days=28), None, "Provider failed"),
            history(35)]
    result = timeline(rows, 25, NOW + timedelta(days=55))
    assert result["qualifying"] == 4
    a, b, c, repeated, gap, failed, _ = result["points"]
    assert c["overlap"] and c["shared"] == 18 and c["new_ids"] == 2 and c["possible_reposts"] == 1
    assert repeated["reason"] and "Missing" in gap["reason"] and failed["size"] is None
    assert [a["median"], b["median"]] == [None, 50000]
    assert sorted(x["rule"] for x in result["alerts"] if x["rule"] != "capture") == ["pay", "skills", "stale"]
    assert all(x["rule"] == "capture" for x in timeline(rows, None, rows[-1].time)["alerts"])
    assert not any("growth" in x["message"] for x in result["alerts"])


def test_missing_snippets_and_missed_weeks_break_repeated_skill_alerts():
    for rows in ([history(0), history(7, snippets=0), history(14)], [history(0), history(7), history(21)]):
        assert not any(a["rule"] == "skills" for a in timeline(rows, 20, rows[-1].time)["alerts"])


def test_private_history_forks_on_filter_and_method_and_preserves_cross_city_rules(tmp_path):
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        seed = search(web)
        path = WATCH + "/" + post(web, WATCH, seed).json()["id"]
        assert post(web, WATCH, seed).json()["id"] == path.split("/")[-1]
        detail = web.get(path + "/captures").json()
        assert len(detail["points"]) == detail["qualifying"] == 1, detail
        assert detail["points"][0]["size"] == 18
        alert = web.get(API + "alerts").json()[0]
        assert post(web, path + "/review", {"token": alert["token"]}).status_code == 200
        assert web.get(API + "alerts").json() == []
        data = {"threshold": 30, "muted": True, "paused": True}
        assert post(web, path, data, "PATCH").status_code == 200
        assert post(web, WATCH, seed).status_code == 409
        assert post(web, path, {**data, "paused": False}, "PATCH").status_code == 200
        assert post(web, WATCH, search(web, "Indore")).json()["id"] != detail["id"]
        store = web.app.state.scout.store("fixture")
        run = seed["run_id"]
        report, manifest = store.brief(run), store.manifest(run)
        plan = strategy(report, manifest)
        key = signature(report, manifest, plan)
        changed = report.model_copy(deep=True)
        changed.run_notes.versions.formula = "new"
        assert signature(changed, manifest, plan) != key
        changed.run_notes.as_of_utc = "2023-01-01T00:00:00Z"
        assert "Different or unavailable capture dates" in compare_briefs(report, changed).blockers
        rows = store.accepted(run)
        assert capture(report, plan, rows[:-1] + [rows[0]]).reason
        assert store.revoke_report(run)
        assert web.get(path + "/captures").status_code == 404
        assert [item["scope"]["location"] for item in web.get(WATCH).json()] == ["Indore"]


def test_three_distinct_dates_share_one_history_with_repeated_postings(tmp_path, monkeypatch):
    class Clock(datetime):
        current = NOW

        @classmethod
        def now(cls, tz=None):
            return cls.current

    monkeypatch.setattr("scout.fixtures.datetime", Clock)
    monkeypatch.setattr("scout.evidence.datetime", Clock)
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        ids = []
        for day in (0, 7, 14):
            Clock.current = NOW + timedelta(days=day)
            ids.append(post(web, WATCH, search(web)).json()["id"])
        assert len(set(ids)) == 1
        path = WATCH + "/" + ids[0]
        controls = {"threshold": 25, "paused": False, "muted": False}
        assert post(web, path, controls, "PATCH").status_code == 200
        detail = web.get(path + "/captures").json()
        assert detail["qualifying"] == 3
        latest = detail["points"][-1]
        assert latest["shared"] == 18 and latest["new_ids"] == 0 and latest["overlap"]
        assert latest["snippets"] == 18 and latest["median"]
        assert sum(item["rule"] == "skills" for item in detail["alerts"]) == 1


def test_schedule_skips_missed_slots_and_admits_once(tmp_path):
    with TestClient(create_app(tmp_path), base_url=BASE) as web:
        seed = search(web)
        ident = post(web, WATCH, seed).json()["id"]
        url = WATCH + "/" + ident + "/schedule"
        when = (datetime.now(UTC) + timedelta(days=2)).replace(second=0, microsecond=0)
        schedule = {"zone": "UTC", "first": when.strftime("%Y-%m-%dT%H:%M"), "weeks": 3, "consent": True}
        assert post(web, url, {**schedule, "consent": False}).status_code == 403
        assert post(web, url, schedule).status_code == 200
        assert post(web, url, schedule).status_code == 409
        watches = web.app.state.watches
        watches.tick(when + timedelta(days=1))
        assert web.get(WATCH).json()[0]["remaining"] == 2
        for _ in range(2):
            watches.tick(when + timedelta(days=7))
        with watches.connect() as db:
            slots = db.execute("SELECT run FROM captures WHERE slot IS NOT NULL").fetchall()
            assert len(slots) == 1
        wait(web, slots[0][0])
        detail = web.get(WATCH + "/" + ident + "/captures").json()
        assert len(detail["points"]) == 2 and detail["qualifying"] == 1, detail
        assert all(p["run"] for p in detail["points"])
        web.app.state.scout.store("fixture").revoke_report(seed["run_id"])
        watches.tick(when + timedelta(days=14))
        with watches.connect() as db:
            assert db.execute("SELECT remaining FROM watches").fetchone()[0] == 0
            assert db.execute("SELECT count(*) FROM captures").fetchone()[0] == 2


def test_shared_watch_ownership_and_no_shared_schedule(tmp_path):
    origin = "https://scout.test"
    accounts = Accounts(tmp_path / "shared" / "accounts.db")
    keys = [accounts.issue_key(user) for user in ("alice", "bob")]
    with TestClient(create_app(tmp_path, shared=SharedConfig(origin)), base_url=origin) as web:
        assert web.get(WATCH).status_code == 401
        post(web, API + "session", {"access_key": keys[0]})
        body = search(web)
        path = WATCH + "/" + post(web, WATCH, body).json()["id"]
        assert post(web, path + "/schedule", {"zone": "UTC", "first": "2030-01-01T10:00",
                                               "weeks": 1, "consent": True}).status_code == 403
        post(web, API + "session", {"access_key": keys[1]})
        assert web.get(WATCH).json() == web.get(API + "alerts").json() == []
        assert web.get(path + "/captures").status_code == 404
        assert post(web, WATCH, body).status_code == 404
        assert post(web, path, {}, "DELETE").status_code == 404
