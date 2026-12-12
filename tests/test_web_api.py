from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout import brief_questions
from scout.api import create_app
from scout.cli import main as cli_main
from scout.config import ModelSettings, Settings
from scout.contracts import ProviderPage
from scout.evidence import EvidenceStore
from scout.fixtures import FixtureJobs
from scout.models import ModelError, ModelResult
from scout.ports import ProviderError
from scout.render import publish_brief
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


def test_saved_brief_questions_are_scoped_and_do_not_use_providers(tmp_path, monkeypatch):
    def unexpected_model(*_args, **_kwargs):
        pytest.fail("Questions on synthetic fixtures must never invoke a model.")

    monkeypatch.setattr(brief_questions, "ChatModels", unexpected_model)
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        run_id = finished(web, path)["run"]["run_id"]
        store = EvidenceStore(tmp_path / "search-fixtures" / "evidence.db")
        usage = store.usage(run_id)
        check = path + "/questions"
        response = web.post(check, headers=HEADERS, json={
            "question": "  What's the typical advertised pay in this brief?  ", "use_ai": True,
        })
        assert response.status_code == 200
        assert response.headers["cache-control"] == "no-store"
        assert response.json() == {"finding_ids": ["pay_median"], "mode": "saved", "fallback": None}
        assert web.post(check, headers=HEADERS, json={"question": "Top skill?"}).json()["finding_ids"] == ["skill_1"]
        assert web.post(check, headers=HEADERS, json={"question": "Which skills were required?"}).json()["finding_ids"] == [
            "requested_skill_1", "requested_skill_2", "requested_skill_3",
        ]
        other_market = web.post(check, headers=HEADERS, json={"question": "What is the typical pay in London?"})
        assert other_market.json()["finding_ids"] == []
        assert web.post(check, json={"question": "salary"}).status_code == 403
        for value in ("  ", "x" * 701):
            assert web.post(check, headers=HEADERS, json={"question": value}).status_code == 422
        assert web.post(check, headers=HEADERS, json={"question": "salary", "use_ai": "true"}).status_code == 422
        assert web.post(check.replace("/fixture/", "/live/"), headers=HEADERS, json={"question": "salary"}).status_code == 404
        assert store.usage(run_id) == usage


def test_live_question_ai_is_opt_in_bounded_and_validated(tmp_path, monkeypatch):
    with open_runtime(tmp_path, live=False, search=True) as service:
        run_id = service.start(CLEAR).run_id
        brief = service.brief(run_id)
        brief.run_notes.fixture = False
        before = service.store.usage(run_id)
        with service.store.connect() as db:
            db.execute("UPDATE runs SET brief_json=? WHERE run_id=?", (brief.model_dump_json(), run_id))

    replies = iter([
        {"finding_ids": ["pay_median", "pay_disclosure"], "insufficient_evidence": False},
        {"finding_ids": ["pay_median", "other_run_finding"], "insufficient_evidence": False},
        {"finding_ids": [], "insufficient_evidence": True},
        None,
    ])
    calls = []

    class FakeModel:
        def __init__(self, _settings, *, timeout, max_tokens):
            assert (timeout, max_tokens) == (8, 300)

        def answer_brief(self, payload):
            calls.append(payload)
            assert set(payload) == {"question", "scope", "report_status", "salary_band_available", "findings"}
            assert "posting_ids" not in payload["findings"][0]
            response = next(replies)
            if response is None:
                raise ModelError("provider_failed")
            return ModelResult(response)

    monkeypatch.setattr(ModelSettings, "from_env", lambda: ModelSettings("test-key", "test-model"))
    monkeypatch.setattr(brief_questions, "ChatModels", FakeModel)
    monkeypatch.setattr(brief_questions, "_MODEL_CALLS_PER_HOUR", 4)
    path = f"/api/v1/live/runs/{run_id}"
    with client(tmp_path) as web:
        def ask(question, use_ai=False):
            response = web.post(path + "/questions", headers=HEADERS, json={"question": question, "use_ai": use_ai})
            assert response.status_code == 200, response.text
            return response.json()

        assert ask("Pay") == {"finding_ids": ["pay_median"], "mode": "saved", "fallback": None}
        assert not calls
        assert ask("What does the brief say about compensation?", True) == {
            "finding_ids": ["pay_median", "pay_disclosure"], "mode": "ai", "fallback": None,
        }
        assert ask("Pay", True) == {"finding_ids": ["pay_median"], "mode": "saved", "fallback": "unavailable"}
        assert ask("How much is pay in London?", True) == {"finding_ids": [], "mode": "saved", "fallback": None}
        assert len(calls) == 2
        assert ask("How many applicants were rejected?", True) == {"finding_ids": [], "mode": "ai", "fallback": None}
        assert ask("Pay", True)["fallback"] == "unavailable"
        assert ask("Pay", True) == {"finding_ids": ["pay_median"], "mode": "saved", "fallback": "limit"}
        assert len(calls) == 4
        assert web.get(path + "/export/json").json() == publish_brief(brief).model_dump(mode="json")
    assert EvidenceStore(tmp_path / "evidence.db").usage(run_id) == before


def test_sparse_legacy_pay_stays_visible_only_as_posting_evidence(tmp_path):
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        run_id = finished(web, path)["run"]["run_id"]
        store = web.app.state.scout.store("fixture")
        raw = store.brief(run_id)
        raw.recommendations.salary_band = None
        for item in raw.insights:
            if item.id in {"pay_q1", "pay_median", "pay_q3"}:
                item.value, item.support_count = 40_000, 1
                item.posting_ids = item.posting_ids[:1]
                item.statement = "Comparable pay was USD 40,000 per year."
        with store.connect() as db:
            db.execute("UPDATE runs SET brief_json=? WHERE run_id=?", (raw.model_dump_json(), run_id))
        public = web.get(path + "/brief").json()
        assert public["pay_benchmark"] == {"status": "insufficient", "observations": 1, "eligible": 6}
        assert web.get(path + "/export/json").json() == public
        markdown = web.get(path + "/export/md").text
        assert "Insufficient sample" in markdown and "40,000" not in markdown
        for finding in public["insights"]:
            if finding["id"] in {"pay_q1", "pay_median", "pay_q3"}:
                assert finding["value"] is None and "Insufficient sample" in finding["statement"]
        evidence = web.get(path + "/evidence/pay_median").json()
        assert evidence["finding"]["value"] is None
        assert evidence["postings"][0]["pay"]["annual_midpoint"] == 40_000
        assert next(item for item in store.brief(run_id).insights if item.id == "pay_median").value == 40_000


def test_pause_restarts_resume_and_rejects_stale_interrupt(tmp_path):
    with client(tmp_path) as web:
        path = start(web, AMBIGUOUS)
        pending = finished(web, path)["run"]
        assert pending["status"] == "waiting_input"
        assert pending["progress_counts"]["jobs_calls"] == 0

    with client(tmp_path) as web:
        library = "/api/v1/fixture/library?view=needs_input&q=" + pending["run_id"]
        listing = web.get(library)
        assert listing.status_code == 200, listing.text
        [item] = listing.json()["items"]
        assert item["run_id"] == pending["run_id"]
        assert item["status"] == "waiting_input" and item["accepted_ads"] is None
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
        assert web.get(library).json()["items"] == []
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


def test_accepted_start_is_recoverable_after_restart_before_the_first_checkpoint(tmp_path, monkeypatch):
    with client(tmp_path) as web:
        runtime = web.app.state.scout

        def cannot_dispatch(*_):
            raise RuntimeError("Worker exited before dispatch")

        monkeypatch.setattr(runtime._executor, "submit", cannot_dispatch)
        path = start(web, CLEAR)
        key = "fixture", path.split("/")[-1]
        assert runtime.journal.pending(key).payload == {"request": CLEAR}
        assert not runtime.store("fixture").has_run(key[1])

    with client(tmp_path) as web:
        parked = web.get(path)
        assert parked.status_code == 200
        assert parked.json()["run"] is None
        assert parked.json()["activity"] == {
            "active": False, "recoverable": True, "operation": "start", "events": [], "error_code": None,
        }
        post(web, path + "/recover", {})
        view = finished(web, path)
        assert view["run"]["status"] == "complete"
        assert not view["activity"]["recoverable"]
        assert web.app.state.scout.journal.pending(key) is None
        assert web.get(path + "/brief").json()["run_notes"]["accepted_ads"] == 6


def test_recovering_an_already_consumed_resume_does_not_repeat_the_search(tmp_path, monkeypatch):
    with client(tmp_path) as web:
        path = start(web, AMBIGUOUS)
        pending = finished(web, path)["run"]
        answers = dict(zip(
            (question["id"] for question in pending["pending_questions"]),
            ["Mechanical engineer", "Austin, Texas"], strict=True,
        ))

        def cannot_settle(*_):
            raise OSError("Worker exited before settling the journal")

        monkeypatch.setattr(web.app.state.scout.journal, "finish", cannot_settle)
        post(web, path + "/resume", {"interrupt_id": pending["interrupt_id"], "answers": answers})
        saved = finished(web, path)
        assert saved["run"]["status"] == "complete" and saved["activity"]["recoverable"]

    with client(tmp_path) as web:
        post(web, path + "/recover", {})
        recovered = finished(web, path)
        assert recovered["run"] == saved["run"]
        assert not recovered["activity"]["recoverable"]
        assert len(web.get(path + "/brief").json()["run_notes"]["exchanges"]) == 1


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
