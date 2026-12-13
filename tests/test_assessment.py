"""Regression cases from the assessment audit. No external requests."""
import json
from datetime import UTC, datetime

import httpx
import pytest

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.config import Limits
from scout.contracts import HiringRequest, Posting, ProviderPage
from scout.metrics import analyse_market
from scout.models import ChatModels, ModelResult
from scout.runtime import ProviderSetupError, live_capabilities, open_runtime
from scout.sample import write_sample


@pytest.fixture
def provider_env(monkeypatch):
    def offline(*args, **kwargs):
        pytest.fail("Unexpected provider request")

    monkeypatch.setattr(httpx.Client, "send", offline)
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    monkeypatch.setenv("ADZUNA_COUNTRIES", "us,gb,in")


@pytest.mark.parametrize(("request_text", "city", "country"), [
    ("Data Analyst, London, UK", "London", "gb"),
    ("Software Engineer, Seattle, Washington", "Seattle, Washington", "us"),
    ("Software Engineer, Austin, Texas", "Austin, Texas", "us"),
    ("Data Analyst, New York, NY", "New York, New York", "us"),
    ("Senior Data Analyst, Austin, TX", "Austin, Texas", "us"),
    ("Software Engineer in Bristol, United Kingdom", "Bristol", "gb"),
])
def test_clear_local_scope(tmp_path, provider_env, request_text, city, country):
    with open_runtime(tmp_path, live=True, search=True) as service:
        result = service.start(request_text, review_search_plan=True)
        assert result.stage == "search_plan_interrupt"
        assert result.scope.location == city and result.scope.country == country
        assert result.scope.seniority == ("senior" if request_text.startswith("Senior") else None)
        assert not result.progress_counts["jobs_calls"] and not result.progress_counts["model_calls"]


def test_discipline_reply_keeps_market(tmp_path, provider_env):
    with open_runtime(tmp_path, live=True, search=True) as app:
        paused = app.start("Engineer, Seattle, WA", review_search_plan=True)
        question, = paused.pending_questions
        ready = app.resume(paused.run_id, paused.interrupt_id, {question.id: "Software"})
        assert ready.scope.location == "Seattle, Washington" and ready.scope.role == "Software Engineer"
        assert ready.progress_counts["jobs_calls"] == 0


def test_assessment_cannot_downgrade(tmp_path, provider_env, monkeypatch):
    assert live_capabilities()["execution_mode"] == "local"
    monkeypatch.setenv("SCOUT_ASSESSMENT_MODE", "1")
    assert not live_capabilities()["live_configured"]
    with pytest.raises(ProviderSetupError) as exc:
        open_runtime(tmp_path, live=True, search=True)
    assert "TRANSFER" in exc.value.detail
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    assert not live_capabilities()["live_configured"]
    monkeypatch.setenv("GEMINI_API_KEY", "test")
    assert live_capabilities()["model_review"]


def test_assessment_model_selection_review_and_grounded_scope(tmp_path, monkeypatch, provider_env):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    monkeypatch.setenv("GEMINI_API_KEY", "offline")
    proposed = HiringRequest(role="Data Analyst", location="Bangalore", country="IN", seniority="senior",
                             currency="USD", work_mode="remote", days=7)
    monkeypatch.setattr(ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()}))
    calls = []

    def select(self, payload):
        query = payload["approved_queries"][0]
        calls.append(query)
        return ModelResult([{"name": "search_jobs", "arguments": query}])

    def fetch(self, query, page):
        assert calls == [query.model_dump()] and page == 1
        posting = Posting(posting_id="a", source_id="1", title="Data Analyst",
                          locations=["Bengaluru", "India"], description="SQL required.")
        return ProviderPage(postings=[posting], returned_rows=1, exhausted=True)

    def review(self, payload):
        assert payload["postings"][0]["posting_id"] == "a"
        return ModelResult({"records": [{"posting_id": "a", "relevant": True}]})

    monkeypatch.setattr(ChatModels, "select", select)
    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    monkeypatch.setattr(ChatModels, "extract", review)
    text = "Data Analyst, Bengaluru"
    with open_runtime(tmp_path, live=True, search=True, assessment=True, limits=Limits(target=1)) as app:
        r = app.start(text)
        assert r.status == "complete"
        assert r.scope == HiringRequest(role="Data Analyst", location="Bengaluru", country="in")
        assert calls[0]["days"] == 30
        dest = tmp_path / "verified"
        original = app.brief(r.run_id)
        write_sample(app.store, r.run_id, request=text, journey="clear", expected_fixture=False,
                     directory=dest, recheck_skills=True)
        assert app.brief(r.run_id) == original
        brief = json.loads((dest / "brief.json").read_bytes())
        assert brief["recommendations"]["skills"] == ["SQL"]
        assert brief["run_notes"]["versions"]["execution_mode"] == "gemini"
        assert brief["run_notes"]["counts"]["model_review_calls_ok"] == 1
        assert "Successful model selections 1" in (dest / "brief.md").read_text(encoding="utf8")


@pytest.mark.parametrize(("text", "expected"), [
    ("Python is required. SQL is preferred. Tableau is not required.", ["Python", "SQL"]),
    ("Postgres is preferred. PostgreSQL required. PostgreSQL required.", ["PostgreSQL"]),
    ("React.js and C++ required. JavaScript is optional.", ["C++", "React"]),
    ("Requirements analysis and data modeling.", []),
    ("No prior Python experience required. SQL is preferred.", ["SQL"]),
    ("Our stack uses SQL and Python. Travel required.", []),
    ("SQL required, Python preferred, Tableau not required.", ["SQL", "Python"]),
    ("Python is requir", []),
    ("", []),
])
def test_local_requests_have_direct_evidence(text, expected):
    scope = HiringRequest(role="Data Analyst", location="Pune", country="in")
    p = Posting(posting_id="case1", source_id="1", title="Data Analyst", description=text)
    pair = p, local_review(scope, p)
    result = analyse_market(scope, [pair, pair], at=datetime.now(UTC), window_days=30, incomplete=False)
    assert result.recommendations.skills == expected
    for finding in result.findings:
        if finding.id.startswith("requested_skill_"):
            assert finding.confidence == "Low" and finding.support_count == 1
