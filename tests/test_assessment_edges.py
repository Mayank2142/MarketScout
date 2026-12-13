"""Independent audit challenges. Offline only. Run with pytest -q --tb=short."""

from datetime import UTC, datetime

import httpx
import pytest

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.contracts import Extraction, HiringRequest, Posting, SkillMention
from scout.grounding import exclude_reason, ground
from scout.metrics import analyse_market
from scout.models import ChatModels, ModelResult
from scout.runtime import open_runtime
from scout.salary import observe_pay


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def block(*args, **kw):
        pytest.fail("No network allowed")

    monkeypatch.setattr(httpx.Client, "send", block)
    for key, val in {
        "PYTHON_DOTENV_DISABLED": "1",
        "SCOUT_ADZUNA_MODEL_TRANSFER": "0",
        "ADZUNA_APP_ID": "test",
        "ADZUNA_APP_KEY": "test",
        "GEMINI_API_KEY": "test",
        "ADZUNA_COUNTRIES": "gb,in,us",
        "SCOUT_ASSESSMENT_MODE": "0",
    }.items():
        monkeypatch.setenv(key, val)


@pytest.mark.parametrize("city,state", [("Austin", "TX"), ("Seattle", "WA"), ("New York", "NY")])
def test_state_abbreviations(tmp_path, city, state):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start(f"Software Engineer, {city}, {state}", review_search_plan=True)
        assert r.stage == "search_plan_interrupt" and r.scope.location.startswith(city)


@pytest.mark.parametrize(
    "extra,proposed",
    [
        ("working from home only", {"work_mode": "remote"}),
        ("salary in US dollars", {"currency": "USD"}),
        ("past two weeks", {"days": 14}),
        ("entry-level", {"seniority": "junior"}),
        ("remote", {"work_mode": "remote"}),
        ("past 14 days", {"days": 14}),
    ],
)
def test_explicit_filter_accepted_or_clarified(tmp_path, monkeypatch, extra, proposed):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    scope = HiringRequest(role="Data Analyst", location="Bengaluru", country="in", **proposed)
    monkeypatch.setattr(ChatModels, "intake", lambda *_: ModelResult({"scope": scope.model_dump()}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Bengaluru, " + extra, review_search_plan=True)
        assert r.stage == "search_plan_interrupt" and r.scope == scope, (extra, r.scope)


@pytest.mark.parametrize(
    "request_text,city,country",
    [
        ("Data Analyst, London, UK", "London", "us"),
        ("Data Analyst, Portland, ME", "Portland", "us"),
        ("Data Analyst, Springfield, Illinois", "Springfield, Missouri", "us"),
        ("Data Analyst, London, UK", "London", "gb"),
    ],
)
def test_model_market_must_match(tmp_path, monkeypatch, request_text, city, country):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    scope = HiringRequest(role="Data Analyst", location=city, country=country)
    monkeypatch.setattr(ChatModels, "intake", lambda *_: ModelResult({"scope": scope.model_dump()}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(request_text, review_search_plan=True)
        if r.stage != "clarify_interrupt":
            assert r.stage == "search_plan_interrupt"
            if "London" in request_text:
                assert r.scope.country == "gb", r.scope
            else:
                assert ("Maine" if "Portland" in request_text else "Illinois") in r.scope.location


def test_single_missing_market(tmp_path):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas", review_search_plan=True)
        assert len(r.pending_questions) == 1
        s = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "Austin"})
        assert s.stage == "search_plan_interrupt" and "Texas" in s.scope.location, (
            s.stage,
            s.pending_questions,
        )


scope = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


@pytest.mark.parametrize(
    "words,expected",
    [
        ("Python is required. SQL preferred. Tableau is not required.", ["Python", "SQL"]),
        ("PostgreSQL preferred. Postgres required.", ["PostgreSQL"]),
        ("Python is not a requirement.", []),
        ("Python is not required but SQL is essential.", ["SQL"]),
        ("We require 3 years of Python experience.", ["Python"]),
        ("Must have 5+ years of SQL experience.", ["SQL"]),
        ("Strong SQL skills are a must.", ["SQL"]),
        ("SQL is required only for the team lead, not for this role.", []),
        ("Candidates must have Python and SQL.", ["Python", "SQL"]),
        ("We prefer candidates with Python experience.", ["Python"]),
        ("No SQL required. Python is preferred.", ["Python"]),
        ("Knowledge of SQL is not mandatory.", []),
        ("Postgres and PostgreSQL are required.", ["PostgreSQL"]),
        ("We use SQL. A license is required.", []),
        ("Functional requirements analysis and data modeling.", []),
    ],
)
def test_skill_evidence(words, expected):
    p = Posting(posting_id="1", source_id="1", title="Data Analyst", description=words)
    r = local_review(scope, p)
    m = analyse_market(scope, [(p, r)], at=datetime.now(UTC), window_days=30, incomplete=False)
    assert m.recommendations.skills == expected, (words, m.recommendations.skills)


@pytest.mark.parametrize(
    "period,hours,expected",
    [
        ("hourly", "Full-time, 40 hours per week.", 104000),
        ("monthly", "Full-time.", 600),
        ("annual", "Full-time.", 50),
        ("hourly", "Full-time, 20-30 hours per week.", None),
        ("hourly", "Full-time, 30 hours per week or 35 hours per week.", None),
    ],
)
def test_pay(period, hours, expected):
    p = Posting(
        posting_id="1",
        source_id="1",
        title="Data Analyst",
        description=hours,
        salary_currency="USD",
        salary_min=50,
        salary_max=50,
        salary_predicted=False,
        salary_period=period,
    )
    o = observe_pay(p, local_review(scope, p), "us")
    if expected is None:
        assert o.annual is None and o.reason and o.disclosed, (hours, o)
    else:
        assert o.annual == expected


def test_explicit_hours_cannot_generate_40_hour_band():
    s = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")
    rows = []
    for n in range(5):
        p = Adzuna._parse(
            {
                "id": str(n),
                "title": "Data Analyst",
                "contract_time": "full_time",
                "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                "description": "Hourly rate: $50 per hour. Full-time, 20-30 hours per week.",
            },
            "us",
        )
        assert not exclude_reason(p, s, datetime.now(UTC), 30)
        rows.append((p, local_review(s, p)))
    m = analyse_market(s, rows, at=datetime.now(UTC), window_days=30, incomplete=False)
    assert m.recommendations.salary_band is None


@pytest.mark.parametrize(
    "message,role,city,country",
    [
        ("Data Analyst, London, GB", "Data Analyst", "London", "us"),
        ("Data Analyst, London, U.K.", "Data Analyst", "London", "us"),
        ("Data Analyst, London, US", "Data Analyst", "London", "gb"),
        ("Data Analyst, London, United Kingdom", "Data Analyst", "London", "us"),
        ("Data Analyst, Bengaluru, remote preferred", "Data Analyst", "Bengaluru", "in"),
        ("Data Analyst, Bengaluru, not remote", "Data Analyst", "Bengaluru", "in"),
        (
            "Data Analyst, Bengaluru, last 7 days or past two weeks",
            "Data Analyst",
            "Bengaluru",
            "in",
        ),
        ("Data Analyst, Bengaluru, past two months", "Data Analyst", "Bengaluru", "in"),
    ],
)
@pytest.mark.parametrize("plan", [False, True])
def test_invalid_scope_cannot_reach_any_search(
    tmp_path, monkeypatch, message, role, city, country, plan
):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposed = HiringRequest(role=role, location=city, country=country)
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(message, review_search_plan=plan)
        assert r.stage == "clarify_interrupt" and r.progress_counts["jobs_calls"] == 0


@pytest.mark.parametrize(
    "answer,expected",
    [("Austin", "Austin, Texas"), ("statewide", "Texas"), ("Seattle, WA", "Seattle, Washington")],
)
def test_answer_ids_survive_restart(tmp_path, answer, expected):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Engineer, Texas", review_search_plan=True)
        role, market = r.pending_questions
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.resume(r.run_id, r.interrupt_id, {market.id: answer, role.id: "Software Engineer"})
        assert r.stage == "search_plan_interrupt" and r.scope.location == expected
        assert r.progress_counts["jobs_calls"] == 0


@pytest.mark.parametrize(
    "words,label,proposed,expected",
    [
        ("We require 3 years of Python experience.", "Python", "required", "required"),
        ("Must have 5+ years of SQL experience.", "SQL", "required", "required"),
        ("Strong SQL skills are a must.", "SQL", "required", "required"),
        ("We prefer candidates with Python experience.", "Python", "preferred", "preferred"),
        (
            "SQL is required only for the team lead, not for this role.",
            "SQL",
            "required",
            "mentioned",
        ),
        ("SQL is required only if promoted.", "SQL", "required", "mentioned"),
        ("SQL is required, not for this role.", "SQL", "required", "mentioned"),
        ("SQL is required only for managers. Python preferred.", "SQL", "required", "mentioned"),
        ("SQL is requir...", "SQL", "required", "mentioned"),
    ],
)
def test_model_proposals_checked_against_full_context(words, label, proposed, expected):
    ad = Posting(posting_id="1", source_id="1", title="Data Analyst", description=words)
    quote = "SQL is required" if words.startswith("SQL is required") else words.rstrip(".")
    review = Extraction(
        posting_id="1",
        relevant=True,
        skills=[SkillMention(label=label, requirement=proposed, quote=quote)],
    )
    assert ground(review, ad).skills[0].requirement == expected
    assert (
        next(s for s in local_review(scope, ad).skills if s.label == label).requirement == expected
    )


@pytest.mark.parametrize(
    "hours,amount,assumed",
    [
        ("Full-time, 30 hrs/week", 78000, False),
        ("Full-time", 104000, True),
        ("Full-time, 25 to 35 hours a week", None, False),
        ("Full-time, 30+ hours/week", None, False),
        ("Part-time, 30 hours per week", None, False),
        ("Full-time, 0 hours per week", None, False),
    ],
)
def test_hourly_benchmark_schedule(hours, amount, assumed):
    ad = Posting(
        posting_id="1",
        source_id="1",
        title="Data Analyst",
        description=hours,
        salary_currency="USD",
        salary_min=50,
        salary_max=50,
        salary_predicted=False,
        salary_period="hourly",
    )
    pay = observe_pay(ad, local_review(scope, ad), "us")
    assert pay.disclosed and pay.annual == amount and pay.assumed_hours == assumed
    if amount is None:
        assert pay.reason
