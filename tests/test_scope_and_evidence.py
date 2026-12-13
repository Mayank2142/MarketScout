"""Independent tests against MarketScout 5a99e2e. No network or real provider requests."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import ground_review, local_review
from scout.api import create_app
from scout.brief_questions import BriefAssistant
from scout.compare import compare_briefs
from scout.config import Limits
from scout.contracts import (
    ApprovePlan,
    EditPlanScope,
    Extraction,
    HiringRequest,
    Posting,
    ProviderPage,
    SkillMention,
)
from scout.metrics import analyse_market
from scout.models import ChatModels, ModelResult
from scout.runtime import open_runtime
from scout.salary import observe_pay


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("Network forbidden"))
    for k, v in {
        "PYTHON_DOTENV_DISABLED": "1",
        "SCOUT_ADZUNA_MODEL_TRANSFER": "0",
        "SCOUT_ASSESSMENT_MODE": "0",
        "ADZUNA_APP_ID": "test",
        "ADZUNA_APP_KEY": "test",
        "GEMINI_API_KEY": "test",
        "ADZUNA_COUNTRIES": "us,gb,in",
    }.items():
        monkeypatch.setenv(k, v)


scope = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


def ad(text, i=1, **fields):
    return Posting(
        posting_id=str(i), source_id=str(i), title="Data Analyst", description=text, **fields
    )


@pytest.mark.parametrize(
    "text,expected",
    [
        ("SQL is required for other teams, not this position.", []),
        ("SQL is required for managers only.", []),
        ("Python is no longer required.", []),
        ("SQL is not strictly required.", []),
        ("Python is preferred but not required.", ["Python"]),
        ("We require SQL or Python.", ["Python", "SQL"]),
        ("Must have experience with Python and SQL.", ["Python", "SQL"]),
        ("We require at least 3 years of Python experience.", ["Python"]),
        ("SQL is a must-have.", ["SQL"]),
        ("We require 3+ years' experience with SQL.", ["SQL"]),
        ("Excel skills required. SQL is optional.", ["Microsoft Excel"]),
        ("SQL is required if you join the analytics team, not for this position.", []),
        ("No prior knowledge of SQL is required.", []),
        ("Python is preferred for our other roles only.", []),
        ("Candidates without Python experience are welcome.", []),
        ("Postgres required. PostgreSQL is preferred.", ["PostgreSQL"]),
        ("SQL is required. Python is not necessary.", ["SQL"]),
        ("Our company uses SQL. A driver's license is required.", []),
        ("Must have strong Python programming skills.", ["Python"]),
        ("Our database team requires SQL. This job does not.", []),
        ("We prefer SQL, but Python is mandatory.", ["Python", "SQL"]),
    ],
)
def test_skill(text, expected):
    p = ad(text)
    m = analyse_market(
        scope, [(p, local_review(scope, p))], at=datetime.now(UTC), window_days=30, incomplete=False
    )
    assert sorted(m.recommendations.skills) == sorted(expected), (text, m.recommendations.skills)


@pytest.mark.parametrize(
    "text,expected",
    [
        ("20-30 h/week", None),
        ("20-30 hrs/week", None),
        ("20 to 30 hours per week", None),
        ("30 h/wk", 78000),
        ("30 hours a week", 78000),
        ("20 or 30 hours weekly", None),
        ("between 20 and 30 hours per week", None),
        ("30-hour workweek", 78000),
        ("37.5 hours/week", 97500),
        ("40 hours per week", 104000),
        ("hours vary by week", None),
        ("20/30 hours per week", None),
        ("25 hours per week, sometimes 35 hours per week", None),
        ("30 hours per week minimum", None),
        ("up to 30 hours per week", None),
        ("20 hours/week or 30 hours/week", None),
        ("30 to 40h/week", None),
    ],
)
def test_schedule(text, expected):
    rows = []
    for i in range(5):
        p = ad(
            "Full time, " + text,
            i,
            salary_currency="USD",
            salary_min=50,
            salary_max=50,
            salary_predicted=False,
            salary_period="hourly",
            contract_time="full_time",
        )
        rows.append((p, local_review(scope, p)))
    o = observe_pay(*rows[0], "us")
    m = analyse_market(scope, rows, at=datetime.now(UTC), window_days=30, incomplete=False)
    if expected is None:
        assert (
            o.disclosed and o.reason and o.annual is None and m.recommendations.salary_band is None
        ), (text, o, m.recommendations.salary_band)
    else:
        assert o.annual == expected and m.recommendations.salary_band.high == expected, (text, o)


@pytest.mark.parametrize(
    "text,city,country",
    [
        ("Data Analyst, London, UK", "London", "us"),
        ("Data Analyst in London UK, remote only", "London", "us"),
        ("Data Analyst in Portland, ME", "Portland, Oregon", "us"),
        ("Data Analyst in Portland, ME", "Portland", "us"),
        ("Data Analyst, Paris, Texas", "Paris", "gb"),
        ("Data Analyst, Austin, Texas", "Austin, Minnesota", "us"),
        ("Data Analyst, Springfield, IL", "Springfield, Missouri", "us"),
        ("Data Analyst, London, UK", "United Kingdom", "gb"),
        ("Data Analyst, Bengaluru, India", "India", "in"),
        ("Data Analyst in London, England", "London", "us"),
        ("Data Analyst in London, England", "London", "gb"),
    ],
)
def test_wrong_market(tmp_path, monkeypatch, text, city, country):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    suggestion = HiringRequest(role="Data Analyst", location=city, country=country)
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": suggestion.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(text, review_search_plan=True)
        if text.endswith("England") and country == "gb":
            assert r.stage == "search_plan_interrupt" and r.scope.country == "gb"
        else:
            assert r.stage == "clarify_interrupt" or r.scope != suggestion, (text, r.scope)


@pytest.mark.parametrize(
    "extra,field,value",
    [
        ("entry level", "seniority", "junior"),
        ("work from home only", "work_mode", "remote"),
        ("past 2 weeks", "days", 14),
        ("past fortnight", "days", 14),
        ("last 48 hours", "days", 2),
        ("posted within the last 24 hours", "days", 1),
        ("remote-only", "work_mode", "remote"),
        ("past two months", "days", 60),
        ("salary in US dollars", "currency", "USD"),
        ("salary in INR", "currency", "INR"),
        ("not a remote role", "work_mode", "onsite"),
        ("no remote work", "work_mode", "onsite"),
        ("non-remote", "work_mode", "onsite"),
        ("remote is not acceptable", "work_mode", "onsite"),
        ("no senior roles", "seniority", "junior"),
        ("salary in Indian rupees", "currency", "INR"),
        ("last 30 days", "days", 30),
    ],
)
def test_constraint(tmp_path, monkeypatch, extra, field, value):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposed = scope.model_copy(update={field: value})
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + extra, review_search_plan=True)
        if extra in {"no senior roles", "past two months"} or value == "onsite":
            assert r.stage == "clarify_interrupt" and r.progress_counts["jobs_calls"] == 0
        else:
            assert r.stage == "search_plan_interrupt" and getattr(r.scope, field) == value, (
                extra,
                r.scope,
            )


@pytest.mark.parametrize(
    "answer",
    [
        "Austin",
        "Austin, Texas",
        "any city",
        "I don't know",
        "not sure",
        "anywhere",
        "wherever",
        "no preference",
        "you decide",
    ],
)
def test_uncertain_reply(tmp_path, answer):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas", review_search_plan=True)
        q = r.pending_questions[0].id
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.resume(r.run_id, r.interrupt_id, {q: answer})
        if answer.startswith("Austin"):
            assert r.scope.location == "Austin, Texas"
        else:
            assert r.stage == "clarify_interrupt", (answer, r.scope)


def test_publication(tmp_path, monkeypatch):
    def fetch(self, query, page):
        jobs = [
            Adzuna._parse(
                {
                    "id": str(n),
                    "title": "Data Analyst",
                    "contract_time": "full_time",
                    "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                    "description": "Full time, 30 h/wk. Hourly rate: $50 per hour. SQL is required for other teams, not this position.",
                    "company": {"display_name": f"Company {n}"},
                },
                "us",
            )
            for n in range(5)
        ]
        return ProviderPage(postings=jobs, returned_rows=5, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True, limits=Limits(target=5)) as app:
        r = app.start("Data Analyst, Austin, Texas")
        assert r.status in ("complete", "partial")
        b = json.loads(app.export(r.run_id, "json"))
        band = b["recommendations"]["salary_band"]
        assert band["low"] == band["high"] == 78000
        assert b["recommendations"]["skills"] == []
        assert b["run_notes"]["counts"]["assumed_full_time_hours_ads"] == 0
        md = app.export(r.run_id, "md")
        assert "78,000" in md and "104,000" not in md and "SQL was requested" not in md


@pytest.mark.parametrize(
    "text,reply",
    [
        ("Data Analyst, Texas", "I don't know"),
        ("Data Analyst, Texas", "wherever"),
        ("Data Analyst, Texas", "you decide"),
        ("Data Analyst, Texas", "no preference"),
        ("Data Analyst, Texas", "Austin"),
    ],
)
def test_before_fetch(tmp_path, monkeypatch, text, reply):
    calls = []

    def fetch(self, query, page):
        calls.append(query.location)
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start(text)
        assert not calls
        q = r.pending_questions[0].id
    with open_runtime(tmp_path, live=True, search=True) as app:
        s = app.resume(r.run_id, r.interrupt_id, {q: reply})
        if reply == "Austin":
            assert calls[0] == "Austin, Texas"
        else:
            assert not calls and s.stage == "clarify_interrupt" and s.run_id == r.run_id


@pytest.mark.parametrize(
    "text,city",
    [
        ("Data Analyst in London, England", "London"),
        ("Data Analyst in Portland, ME", "Portland"),
        ("Data Analyst, London, UK", "London"),
    ],
)
def test_before_api(tmp_path, monkeypatch, text, city):
    calls = []
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")

    def fetch(self, query, page):
        calls.append((query.country, query.location))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    monkeypatch.setattr(
        ChatModels,
        "intake",
        lambda *_: ModelResult(
            {"scope": {"role": "Data Analyst", "location": city, "country": "us"}}
        ),
    )
    monkeypatch.setattr(
        ChatModels,
        "select",
        lambda self, payload: ModelResult(
            [{"name": "search_jobs", "arguments": payload["approved_queries"][0]}]
        ),
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        app.start(text)
        assert not calls


@pytest.mark.parametrize(
    "description,expected",
    [
        ("SQL required. This job does not.", "mentioned"),
        ("SQL required for other teams, not this position.", "mentioned"),
        ("SQL required and this role does not use Python.", "required"),
        ("SQL required. This position doesn't require it.", "mentioned"),
        ("SQL required. This position does not need Python.", "required"),
        ("SQL required. Python is preferred.", "required"),
    ],
)
def test_short_model_quote_preserves_adjacent_role_context(description, expected):
    p = ad(description)
    proposal = Extraction(
        posting_id=p.posting_id,
        relevant=True,
        skills=[SkillMention(label="SQL", requirement="required", quote="SQL required")],
    )
    for result in (ground_review(proposal, p, "us"), local_review(scope, p)):
        assert next(s.requirement for s in result.skills if s.label == "SQL") == expected


@pytest.mark.parametrize(
    "phrase,days", [("last 48 hours", 2), ("past fortnight", 14), ("last 24 hours", 1)]
)
def test_approved_edited_market_and_window_survive_expansion(tmp_path, monkeypatch, phrase, days):
    calls = []

    def fetch(self, query, page):
        calls.append((query.country, query.location, query.days))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + phrase, review_search_plan=True)
        assert r.stage == "search_plan_interrupt" and not calls
        change = app.review_plan(
            r.run_id, r.interrupt_id, EditPlanScope(action="edit_scope", location="Portland, ME")
        )
        assert change.stage == "search_plan_interrupt" and not calls
        assert change.scope.days == days
        app.review_plan(r.run_id, change.interrupt_id, ApprovePlan(action="approve"))
        assert len(calls) > 1 and set(calls) == {("us", "Portland, Maine", days)}


def test_vague_resume_never_dispatches_and_stops_at_limit(tmp_path):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas")
        for reply in ["no preference", "wherever"]:
            r = app.resume(r.run_id, r.interrupt_id, {q.id: reply for q in r.pending_questions})
            assert r.progress_counts["jobs_calls"] == 0
        assert r.status == "needs_input"


def test_mixed_schedules_match_api_evidence_assistant_and_comparison(tmp_path, monkeypatch):
    def fetch(self, query, page):
        ads = [
            Adzuna._parse(
                {
                    "id": str(i),
                    "title": "Data Analyst",
                    "contract_time": "full_time",
                    "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                    "description": "Hourly rate: $50 per hour. Full time, "
                    + ("30 h/wk" if i < 4 else "20-30 h/week"),
                    "company": {"display_name": f"Company {i}"},
                },
                "us",
            )
            for i in range(6)
        ]
        return ProviderPage(postings=ads, returned_rows=6, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True, limits=Limits(target=6)) as app:
        rid = app.start("Data Analyst, Austin, Texas").run_id
        b = app.brief(rid)
        assert b.run_notes.counts["pay_excluded_variable_weekly_hours"] == 2
        assert b.run_notes.counts["comparable_pay_ads"] == 4
        assert b.recommendations.salary_band is None
        assert (
            not BriefAssistant().answer(b, "What is the median salary?", use_ai=False).finding_ids
        )
        other = app.brief(app.start("Data Analyst, Austin, Texas").run_id)
        comparison = compare_briefs(b, other)
        assert comparison.median_difference is None and comparison.pay_blockers
        exported = json.loads(app.export(rid, "json"))
        assert "Insufficient sample" in app.export(rid, "md")
    url = f"/api/v1/live/runs/{rid}"
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as web:
        report = web.get(url + "/brief").json()
        assert report == exported
        assert report["pay_benchmark"]["status"] == "insufficient"
        assert all(
            f["value"] is None
            for f in report["insights"]
            if f["id"] in {"pay_median", "pay_q1", "pay_q3"}
        )
        detail = web.get(url + "/evidence/pay_disclosure").json()["postings"]
        assert len(detail) == 6
        assert sum(p["pay"]["comparable"] for p in detail) == 4
        assert sum(p["pay"]["exclusion_reason"] == "variable_weekly_hours" for p in detail) == 2


@pytest.mark.parametrize(
    "unsupported,clarifier",
    [
        ("non-remote", "work arrangement"),
        ("remote work is not allowed", "work arrangement"),
        ("last 36 hours", "whole-day"),
    ],
)
def test_replace_unsupported_filter_without_leaking_it(tmp_path, unsupported, clarifier):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + unsupported, review_search_plan=True)
        (question,) = r.pending_questions
        assert clarifier in question.text
        ready = app.resume(
            r.run_id,
            r.interrupt_id,
            {question.id: "Data Analyst, Austin, Texas, onsite, past 2 days"},
        )
        assert ready.stage == "search_plan_interrupt" and ready.progress_counts["jobs_calls"] == 0
        assert ready.scope.days == 2 and ready.scope.work_mode == "onsite"


@pytest.mark.parametrize(
    "message,city,country",
    [
        ("Data Analyst in London, England", "London", "gb"),
        ("Data Analyst in Portland, ME", "Portland, Maine", "us"),
        ("Data Analyst in Cardiff, Wales", "Cardiff", "gb"),
    ],
)
def test_qualified_catalog_markets(tmp_path, message, city, country):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start(message, review_search_plan=True)
        assert r.stage == "search_plan_interrupt"
        assert (r.scope.location, r.scope.country) == (city, country)


def test_model_city_reply_preserves_region(tmp_path, monkeypatch):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")

    def intake(self, payload):
        if not payload["exchanges"]:
            return ModelResult({"questions": ["Which city?"]})
        return ModelResult(
            {"scope": {"role": "Data Analyst", "location": "Austin", "country": "us"}}
        )

    monkeypatch.setattr(ChatModels, "intake", intake)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Texas", review_search_plan=True)
        ready = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "Austin"})
        assert ready.scope.location == "Austin, Texas" and ready.stage == "search_plan_interrupt"
        assert ready.progress_counts["jobs_calls"] == 0
