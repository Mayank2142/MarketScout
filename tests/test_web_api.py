from threading import Event
from time import monotonic, sleep
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout import brief_questions
from scout.api import create_app
from scout.cli import main as cli_main
from scout.config import JobSettings, ModelSettings, Settings
from scout.contracts import AdzunaAttribution, ProviderPage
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


def test_three_market_decision_parity_and_sparse_memo(tmp_path):
    with client(tmp_path) as web:
        def market(request):
            path = start(web, request)
            assert finished(web, path)["run"]["brief_available"]
            return {"source": "fixture", "id": path.split("/")[-1]}

        markets = [market(f"Data Analyst, {city}, India, INR") for city in ("Pune", "Indore")]
        markets.append(market("Senior Data Analyst, Mumbai, India, INR, remote only"))
        url = "/api/v1/decision/"
        data = {"markets": markets, "question": "Where to hire?", "notes": "[link](javascript:alert)"}
        assert web.post(url + "preview", json=data).status_code == 403
        assert web.post(url + "md", headers=HEADERS, json={"markets": markets[:1] * 2}).status_code == 422
        memo = web.post(url + "preview", headers=HEADERS, json=data).json()
        for kind in ("json", "print"):
            assert web.post(url + kind, headers=HEADERS, json=data).json() == memo
        md = web.post(url + "md", headers=HEADERS, json=data).text
        assert "[link](" not in md and "## Human notes" in md
        assert len(memo["pairs"]) == 3
        for pair in memo["pairs"]:
            a, b = markets[pair["left"]], markets[pair["right"]]
            direct = web.get("/api/v1/compare", params={
                "left_source": "fixture", "right_source": "fixture", "left_id": a["id"], "right_id": b["id"],
            }).json()
            assert direct == pair["result"]
            assert pair["pay_label"] in md and pair["disclosure_label"] in md
            if pair["right"] == 1:
                assert direct["median_difference"] == 62500, direct
                assert direct["disclosure_difference"] == pytest.approx(-1 / 18)
            else:
                assert direct["blockers"] and direct["median_difference"] is None
                assert direct["disclosure_difference"] is None
        reverse = web.post(url + "json", headers=HEADERS, json={"markets": markets[1::-1]}).json()
        assert reverse["pairs"][0]["result"]["median_difference"] == -62500
        sparse = {"markets": [markets[2], market("Junior Data Analyst, Delhi, India, onsite"),
                              market("Senior Data Analyst, Austin, Texas, remote only")]}
        result = web.post(url + "json", headers=HEADERS, json=sparse).json()
        assert all(item["median"] is None and item["evidence"] for item in result["markets"])
        assert all(pair["result"]["median_difference"] is None for pair in result["pairs"])
        assert "Insufficient sample" in web.post(url + "md", headers=HEADERS, json=sparse).text
        trace = web.get(RUNS + "/" + markets[1]["id"] + "/evidence/observed_postings").json()
        assert trace["currency"] == "INR" and trace["relevant"] == 18
        assert sum(row["pay"]["comparable"] for row in trace["postings"]) == 17
        assert any(row["verified_skills"][0]["quote"] for row in trace["postings"])
        store = EvidenceStore(tmp_path / "search-fixtures" / "evidence.db")
        assert store.revoke_report(markets[1]["id"])
        for kind in ("preview", "json", "md", "print"):
            assert web.post(url + kind, headers=HEADERS, json=data).status_code == 404


@pytest.mark.parametrize("render", ["render_export", "finding_evidence", "compare_briefs", "decide"])
def test_release_blocks_revocation_during_render(tmp_path, monkeypatch, render):
    from scout import api

    with client(tmp_path) as web:
        path = start(web, CLEAR)
        first = finished(web, path)["run"]["run_id"]
        second = finished(web, start(web, "Data Analyst, Denver, Colorado"))["run"]["run_id"]
        original = getattr(api, render)

        def revoke(*args, **kwargs):
            result = original(*args, **kwargs)
            assert web.app.state.scout.store("fixture").revoke_report(first)
            return result

        monkeypatch.setattr(api, render, revoke)
        if render == "compare_briefs":
            response = web.get("/api/v1/compare", params={
                "left_source": "fixture", "right_source": "fixture", "left_id": first, "right_id": second,
            })
        elif render == "decide":
            response = web.post("/api/v1/decision/json", headers=HEADERS, json={
                "markets": [{"source": "fixture", "id": ident} for ident in (first, second)],
            })
        else:
            response = web.get(path + ("/export/md" if render == "render_export" else "/evidence/observed_postings"))
        assert response.status_code == 404
        assert "Austin" not in response.text


def test_project_question_rechecks_revoked_grant_before_delivery(tmp_path, monkeypatch):
    from scout.retrieval import answer as routing

    with client(tmp_path) as web:
        run_id = finished(web, start(web, CLEAR))["run"]["run_id"]
        base = "/api/v1/projects"
        created = web.post(base, headers=HEADERS, json={"source": "fixture", "name": "Audit"}).json()
        path = base + "/" + created["id"]
        web.post(path + "/runs", headers=HEADERS, json={"run_id": run_id, "revision": 1}).raise_for_status()
        store = EvidenceStore(tmp_path / "search-fixtures" / "evidence.db")
        original = routing._route

        def revoke(*args):
            result = original(*args)
            assert result.claims
            assert store.revoke_report(run_id)
            return result

        monkeypatch.setattr(routing, "_route", revoke)
        body = {"run_ids": [run_id], "question": "Median salary"}
        response = web.post(path + "/questions", headers=HEADERS, json=body)
        assert response.status_code == 404 and "claims" not in response.json()


def client(path):
    return TestClient(create_app(path, path / "site"), base_url=HOST)


def start(web, request, run_id=None, **options):
    run_id = run_id or str(uuid4())
    response = web.post(RUNS, json={"request": request, "run_id": run_id, **options}, headers=HEADERS)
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


def test_plan_pauses_after_clarification_and_applies_edited_limits_after_restart(tmp_path):
    with client(tmp_path) as first:
        path = start(first, AMBIGUOUS, review_search_plan=True)
        clarify = finished(first, path)["run"]
        assert clarify["pending_plan"] is None
        assert clarify["progress_counts"]["jobs_calls"] == 0
        answers = dict(zip((question["id"] for question in clarify["pending_questions"]),
                           ("Data Analyst", "Austin, Texas"), strict=True))
        post(first, path + "/resume", {"interrupt_id": clarify["interrupt_id"], "answers": answers})
        pending = finished(first, path)["run"]
        plan = pending["pending_plan"]
        assert pending["run_id"] == clarify["run_id"]
        assert pending["progress_counts"]["jobs_calls"] == 0
        assert plan["scope"]["location"] == "Austin, Texas"
        assert plan["target_ads"] == 50
        assert max(query["days"] for group in plan["rounds"] for query in group) == 60
        library = first.get("/api/v1/fixture/library?view=needs_input").json()["items"]
        assert [item["run_id"] for item in library] == [pending["run_id"]]

    with client(tmp_path) as second:
        restored = finished(second, path)["run"]
        assert restored["pending_plan"] == plan
        assert restored["interrupt_id"] == pending["interrupt_id"]
        approve = {"interrupt_id": restored["interrupt_id"], "plan": {
            "action": "approve", "target_ads": 1, "alternate_titles": [],
            "allow_window_expansion": False,
        }}
        post(second, path + "/plan", {**approve, "interrupt_id": clarify["interrupt_id"]})
        assert finished(second, path)["activity"]["error_code"] == "stale_interrupt"
        post(second, path + "/resume", {"interrupt_id": restored["interrupt_id"], "answers": answers})
        assert finished(second, path)["activity"]["error_code"] == "wrong_interrupt_kind"
        invalid = {**approve, "plan": {**approve["plan"], "alternate_titles": ["Unapproved title"]}}
        post(second, path + "/plan", invalid)
        refused = finished(second, path)
        assert refused["activity"]["error_code"] == "invalid_search_plan"
        assert refused["run"]["progress_counts"]["jobs_calls"] == 0

        post(second, path + "/plan", approve)
        completed = finished(second, path)["run"]
        assert completed["run_id"] == pending["run_id"]
        assert completed["brief_available"]
        brief = second.get(path + "/export/json").json()
        notes = brief["run_notes"]
        approved = notes["search_plan"]["approved"]
        assert notes["search_plan"]["proposed"] == plan
        assert notes["search_coverage"]["target_ads"] == approved["target_ads"] == 1
        assert [(query["title"], query["days"]) for group in approved["rounds"] for query in group] == [
            ("Data Analyst", 30),
        ]
        assert "**Approved search plan** 1 relevant postings" in second.get(path + "/export/md").text
        post(second, path + "/plan", approve)
        duplicate = finished(second, path)
        assert duplicate["activity"]["error_code"] is None
        assert duplicate["run"]["progress_counts"]["jobs_calls"] == completed["progress_counts"]["jobs_calls"]


def test_scope_edit_replaces_the_pending_plan_and_cancel_spends_no_jobs_calls(tmp_path):
    with client(tmp_path) as web:
        path = start(web, CLEAR, review_search_plan=True)
        first = finished(web, path)["run"]
        post(web, path + "/plan", {
            "interrupt_id": first["interrupt_id"], "plan": {
                "action": "revise_scope", "request": "Data Analyst, Denver, Colorado",
            },
        })
        edited = finished(web, path)["run"]
        assert edited["pending_plan"]["scope"]["location"] == "Denver, Colorado"
        assert edited["interrupt_id"] != first["interrupt_id"]
        assert edited["progress_counts"]["jobs_calls"] == 0
        post(web, path + "/cancel", {"interrupt_id": edited["interrupt_id"]})
        cancelled = finished(web, path)["run"]
        assert cancelled["status"] == "cancelled"
        assert cancelled["progress_counts"]["jobs_calls"] == 0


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


def _saved_live_report(tmp_path):
    # Build the mock in an isolated directory. The live store needs its own matching origin.
    with open_runtime(tmp_path / "mock-input", live=False, search=True) as service:
        run_id = service.start(CLEAR).run_id
        brief = service.brief(run_id)
    brief.run_notes.fixture = False
    brief.run_notes.provider = "Adzuna"
    brief.run_notes.versions.data_policy = "adzuna-research-v1"
    brief.run_notes.source_attribution = AdzunaAttribution()
    store = EvidenceStore(tmp_path / "evidence.db")
    store.start(run_id, {"mode": "live_intake", "provider": "Adzuna", "policy_version": "adzuna-research-v1"})
    with store.connect() as db:
        db.execute("ATTACH DATABASE ? AS seed", (str(tmp_path / "mock-input/evidence.db"),))
        db.execute("INSERT INTO main.postings SELECT * FROM seed.postings WHERE run_id=?", (run_id,))
    store.save_brief(brief)
    return brief, store.usage(run_id)


def test_live_question_ai_is_opt_in_bounded_and_validated(tmp_path, monkeypatch):
    brief, before = _saved_live_report(tmp_path)
    run_id = brief.run_id
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")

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


def test_single_report_revocation_survives_restart_and_preserves_receipts(tmp_path, capsys):
    with client(tmp_path) as web:
        path = start(web, CLEAR)
        ident = finished(web, path)["run"]["run_id"]
        store = web.app.state.scout.store("fixture")
        before = store.usage(ident)
        assert web.get(path + "/brief").status_code == 200
        args = ["--fixture-search", "--data-dir", str(tmp_path / "search-fixtures")]
        assert cli_main([*args, "revoke-report", ident]) == 0
        assert '"revoked": true' in capsys.readouterr().out
        assert web.get(path + "/brief").status_code == 404
        assert not store.revoke_report(ident)
        assert store.usage(ident) == before
        assert store.accepted(ident)
    with client(tmp_path) as web:
        assert web.get("/api/v1/fixture/library").json()["items"] == []
        for suffix in ("", "/brief", "/export/json", "/export/md", "/evidence/pay_median"):
            assert web.get(path + suffix).status_code == 404
        assert web.post(path + "/questions", headers=HEADERS, json={"question": "Pay"}).status_code == 404
        compare = f"/api/v1/compare?left_source=fixture&left_id={ident}&right_source=fixture&right_id={ident}"
        assert web.get(compare).status_code == 404
        assert web.post(RUNS, headers=HEADERS, json={"request": CLEAR, "run_id": ident}).status_code == 404
        assert cli_main([*args, "export", ident, "--format", "md"]) == 2


def test_fixture_in_live_directory_is_invisible_on_all_read_paths(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        run_id = service.start(CLEAR).run_id
    with client(tmp_path) as web:
        path = f"/api/v1/live/runs/{run_id}"
        assert web.get("/api/v1/live/library").json()["items"] == []
        for suffix in ("", "/brief", "/export/json", "/export/md", "/evidence/pay_median"):
            assert web.get(path + suffix).status_code in {403, 404}
        result = web.post(path + "/questions", headers=HEADERS, json={"question": "Pay", "use_ai": True})
        assert result.status_code in {403, 404}


def test_unapproved_model_transfer_keeps_private_saved_answers(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    monkeypatch.setattr(brief_questions, "ChatModels", lambda *_a, **_kw: pytest.fail("Unexpected transfer"))
    report, _ = _saved_live_report(tmp_path)
    with client(tmp_path) as web:
        path = f"/api/v1/live/runs/{report.run_id}"
        response = web.post(path + "/questions", headers=HEADERS, json={"question": "Pay", "use_ai": True})
        assert response.json() == {"mode": "saved", "finding_ids": ["pay_median"], "fallback": "unavailable"}
        assert web.get(path + "/brief").json()["run_notes"]["source_attribution"]["label"] == "The Adzuna API"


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
        assert repeated["activity"]["error_code"] is None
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
            queued = start(web, CLEAR)
            assert web.get(queued).json()["activity"]["state"] == "queued"
        finally:
            release.set()
        assert finished(web, path)["run"]["status"] == "complete"
        second = finished(web, queued)
        assert second["run"] and second["run"]["status"] == "complete", second["activity"]
        assert starts == [run_id, queued.split("/")[-1]]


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
        preferences = "/api/v1/settings/preferences"
        assert web.post(preferences, json={"preferred_currency": "GBP"}, headers=HEADERS).status_code == 200

        def cannot_dispatch(*_):
            raise RuntimeError("Worker exited before dispatch")

        monkeypatch.setattr(runtime._executor, "submit", cannot_dispatch)
        path = start(web, CLEAR)
        key = "fixture", path.split("/")[-1]
        action = {"request": CLEAR, "preferred_currency": "GBP"}
        assert runtime.journal.pending(key).payload == action
        assert web.post(preferences, json={"preferred_currency": "CAD"}, headers=HEADERS).status_code == 200
        assert start(web, CLEAR, run_id=key[1]) == path
        assert runtime.journal.pending(key).payload == action
        assert not runtime.store("fixture").has_run(key[1])

    with client(tmp_path) as web:
        parked = web.get(path)
        assert parked.status_code == 200
        assert parked.json()["activity"]["state"] in {"queued", "running", "complete"}
        # The dispatcher recovers admissions automatically after the process lock changes hands.
        view = finished(web, path)
        assert view["run"]["status"] == "complete"
        assert view["run"]["scope"]["currency"] == "GBP"
        assert web.get(preferences).json()["preferred_currency"] == "CAD"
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
    monkeypatch.setattr(JobSettings, "from_env", unavailable)
    result, before = _saved_live_report(tmp_path)
    with client(tmp_path) as web:
        assert web.get("/api/v1/settings").json() == {"live_configured": False}
        live = "/api/v1/live/runs/" + result.run_id
        assert web.get(live).json()["read_only"]
        assert web.get(live + "/brief").status_code == 200
        assert web.get(live + "/export/md").status_code == 200
        assert web.get(live + "/evidence/observed_postings").status_code == 200
        with web.app.state.scout.store("live").connect() as db:
            db.execute("DELETE FROM postings WHERE run_id=?", (result.run_id,))
        missing = web.get(live + "/evidence/observed_postings")
        assert missing.status_code == 500 and missing.json()["error"]["code"] == "invalid_saved_brief"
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
