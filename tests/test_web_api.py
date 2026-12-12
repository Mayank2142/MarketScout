from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.cli import main as cli_main
from scout.config import Settings
from scout.contracts import ProviderPage
from scout.evidence import EvidenceStore
from scout.fixtures import FixtureJobs
from scout.ports import ProviderError
from scout.runtime import open_runtime
from scout.service import RunService

HOST = "http://127.0.0.1"
RUNS = "/api/v1/fixture/runs"
HEADERS = {"X-Scout-Request": "1", "Origin": HOST}
CLEAR = "Data Analyst, Austin, Texas"
AMBIGUOUS = "Engineer, Texas"


def client(path):
    return TestClient(create_app(path, path / "site"), base_url=HOST)


def start(web, request, run_id=None):
    run_id = run_id or str(uuid4())
    response = web.post(RUNS, json={"request": request, "run_id": run_id}, headers=HEADERS)
    assert response.status_code == 202, response.text
    assert response.json() == {"run_id": run_id}
    return RUNS + "/" + run_id


def finished(web, path):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        response = web.get(path)
        assert response.status_code == 200, response.text
        data = response.json()
        if not data["activity"]["active"]:
            return data
        sleep(0.025)
    pytest.fail("Web action did not finish")


def post(web, path, body):
    response = web.post(path, json=body, headers=HEADERS)
    assert response.status_code == 202, response.text


def test_report_endpoints_use_saved_read_only_evidence(tmp_path):
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        run_id = path.split("/")[-1]
        settled = finished(web, path)
        assert settled["run"]["status"] == "complete"
        assert settled["run"]["brief_available"]
        assert any(event["stage"] == "review_postings" for event in settled["activity"]["events"])
        store = EvidenceStore(tmp_path / "search-fixtures" / "evidence.db")
        usage = store.usage(run_id)
        report = web.get(path + "/brief")
        assert report.status_code == 200
        report = report.json()
        assert report["run_notes"]["fixture"]
        assert report["run_notes"]["accepted_ads"] == 6
        evidence = web.get(path + "/evidence/pay_median")
        assert evidence.status_code == 200
        assert evidence.json()["finding"]["value"] == 65_000
        assert len(evidence.json()["postings"]) == 6
        assert evidence.json()["postings"][0]["url"] is None
        assert web.get(path + "/evidence/nonexistent").status_code == 404
        markdown = web.get(path + "/export/md")
        assert markdown.status_code == 200
        assert "attachment;" in markdown.headers["content-disposition"]
        assert "Synthetic fixture" in markdown.text
        assert web.get(path + "/export/json").json() == report
        assert web.get(path + "/export/csv").status_code == 422
        assert web.get(path.replace("/fixture/", "/live/") + "/brief").status_code == 404
        assert store.usage(run_id) == usage
        assert start(web, CLEAR, run_id) == path
        assert finished(web, path)["run"]["run_id"] == run_id
        assert store.usage(run_id) == usage


def test_pause_restarts_resume_and_rejects_stale_interrupt(tmp_path):
    with client(tmp_path) as web:
        path = start(web, AMBIGUOUS)
        pending = finished(web, path)["run"]
        assert pending["status"] == "waiting_input"
        assert pending["progress_counts"]["jobs_calls"] == 0

    with client(tmp_path) as web:
        stored = web.get(path).json()["run"]
        assert stored == pending
        answers = dict(zip(
            (item["id"] for item in stored["pending_questions"]),
            ["Mechanical engineer", "Austin, Texas"],
            strict=True,
        ))
        request = {"interrupt_id": stored["interrupt_id"], "answers": answers}
        post(web, path + "/resume", {**request, "answers": {"unknown": "Austin"}})
        assert finished(web, path)["activity"]["error_code"] == "invalid_answers"
        post(web, path + "/resume", request)
        done = finished(web, path)
        assert done["run"]["status"] == "complete"
        assert done["run"]["scope"]["role"] == "Mechanical Engineer"
        post(web, path + "/resume", request)
        repeated = finished(web, path)
        assert repeated["activity"]["error_code"] == "stale_interrupt"
        assert repeated["run"]["progress_counts"] == done["run"]["progress_counts"]
        assert len(web.get(path + "/brief").json()["run_notes"]["exchanges"]) == 1


def test_cancel_and_unknown_id(tmp_path):
    with client(tmp_path) as web:
        path = start(web, AMBIGUOUS)
        run = finished(web, path)["run"]
        post(web, path + "/cancel", {"interrupt_id": run["interrupt_id"]})
        cancelled = finished(web, path)["run"]
        assert cancelled["status"] == "cancelled"
        assert cancelled["progress_counts"]["jobs_calls"] == 0
        assert web.get(path + "/brief").status_code == 404
        assert web.get(RUNS + "/" + str(uuid4())).status_code == 404


def test_active_progress_backpressure_and_duplicate_start(tmp_path, monkeypatch):
    entered, release = Event(), Event()
    original = RunService.start
    starts = []

    def slow_start(service, request, *, run_id, on_progress):
        starts.append(run_id)
        entered.set()
        assert release.wait(10)
        return original(service, request, run_id=run_id, on_progress=on_progress)

    monkeypatch.setattr(RunService, "start", slow_start)
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        run_id = path.split("/")[-1]
        try:
            assert entered.wait(5)
            assert web.get(path).json()["activity"]["active"]
            assert start(web, CLEAR, run_id) == path
            response = web.post(RUNS, json={"request": CLEAR, "run_id": str(uuid4())}, headers=HEADERS)
            assert response.status_code == 409
        finally:
            release.set()
        assert finished(web, path)["run"]["status"] == "complete"
        assert starts == [run_id]


def test_background_failure_can_recover_the_saved_checkpoint(tmp_path, monkeypatch):
    finish = EvidenceStore.finish_call

    def commit_then_stop(self, run_id, key, *args):
        finish(self, run_id, key, *args)
        if key.startswith("model:review:"):
            raise RuntimeError("simulated exit after review receipt")

    with client(tmp_path) as web:
        monkeypatch.setattr(EvidenceStore, "finish_call", commit_then_stop)
        path = start(web, CLEAR)
        stopped = finished(web, path)
        assert stopped["activity"]["error_code"] == "action_failed"
        assert stopped["run"]["status"] == "running"

    monkeypatch.setattr(EvidenceStore, "finish_call", finish)
    with client(tmp_path) as web:
        post(web, path + "/recover", {})
        assert finished(web, path)["run"]["status"] == "complete"
        assert web.get(path + "/brief").json()["run_notes"]["accepted_ads"] == 6


def test_invalid_saved_brief_returns_a_safe_error_on_reads(tmp_path, capsys):
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        run = finished(web, path)["run"]
        directory = tmp_path / "search-fixtures"
        store = EvidenceStore(directory / "evidence.db")
        usage = store.usage(run["run_id"])
        with store.connect() as db:
            db.execute(
                "UPDATE runs SET brief_json=? WHERE run_id=?",
                ("unreadable private brief", run["run_id"]),
            )
        for suffix in ("", "/brief", "/evidence/observed_postings", "/export/md"):
            response = web.get(path + suffix)
            assert response.status_code == 500
            assert response.json() == {"error": {"code": "invalid_saved_brief"}}

        assert cli_main([
            "--fixture-search", "--data-dir", str(directory),
            "export", run["run_id"], "--format", "json",
        ]) == 2
        assert capsys.readouterr().out.strip() == '{"error_code": "invalid_saved_brief"}'
        assert store.usage(run["run_id"]) == usage


def test_read_live_report_when_providers_unconfigured(tmp_path, monkeypatch):
    def unavailable():
        raise ValueError("local settings missing")

    monkeypatch.setattr(Settings, "from_env", unavailable)
    with open_runtime(tmp_path, live=False, search=True) as run:
        result = run.start(CLEAR)
        before = run.store.usage(result.run_id)
    with client(tmp_path) as web:
        assert web.get("/api/v1/settings").json() == {"live_configured": False}
        live = "/api/v1/live/runs/" + result.run_id
        assert web.get(live).json()["read_only"]
        assert web.get(live + "/brief").status_code == 200
        assert web.get(live + "/export/md").status_code == 200
        assert web.get(live + "/evidence/observed_postings").status_code == 200
        response = web.post(live + "/recover", json={}, headers=HEADERS)
        assert response.status_code == 503
        assert response.json() == {"error": {"code": "live_unavailable"}}
    assert EvidenceStore(tmp_path / "evidence.db").usage(result.run_id) == before


def test_verified_empty_and_failed_provider_have_different_outcomes(tmp_path, monkeypatch):
    def empty(*_args):
        return ProviderPage(postings=[], exhausted=True, returned_rows=0)

    def failed(*_args):
        raise ProviderError("jobs_rate_limited")

    with client(tmp_path) as web:
        monkeypatch.setattr(FixtureJobs, "fetch_page", empty)
        path = start(web, CLEAR)
        assert finished(web, path)["run"]["status"] == "complete"
        assert web.get(path + "/brief").json()["run_notes"]["accepted_ads"] == 0

        monkeypatch.setattr(FixtureJobs, "fetch_page", failed)
        path = start(web, CLEAR)
        run = finished(web, path)["run"]
        assert run["status"] == "failed"
        assert not run["brief_available"]
        assert web.get(path + "/brief").status_code == 404


def test_request_boundaries_keep_private_records_out_of_caches(tmp_path):
    payload = {"request": CLEAR, "run_id": str(uuid4())}
    with client(tmp_path) as web:
        assert web.post(RUNS, json=payload).status_code == 403
        response = web.post(RUNS, json=payload, headers={**HEADERS, "Origin": "https://example.org"})
        assert response.status_code == 403
        assert web.post(RUNS, data=payload, headers=HEADERS).status_code == 415
        assert web.post(RUNS, json={**payload, "request": " "}, headers=HEADERS).status_code == 422
        assert web.post(RUNS, json={**payload, "request": "a" * 66_000}, headers=HEADERS).status_code == 413
        assert web.get("/api/v1/settings", headers={"Host": "example.org"}).status_code == 400
        response = web.get("/api/v1/settings")
        assert response.headers["cache-control"] == "no-store"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
        assert "access-control-allow-origin" not in response.headers
        assert web.get("/api/v1/unknown").status_code == 404
