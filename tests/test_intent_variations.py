"""Additional meaning-preserving variations and cross-channel checks. All provider I/O is blocked."""

import json

import httpx
import pytest

from scout.adzuna import Adzuna
from scout.analysis import ground_review, local_review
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
from scout.graph import catalog_intake
from scout.models import ChatModels, ModelResult
from scout.runtime import open_runtime
from scout.salary import explicit_pay, observe_pay

SCOPE = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(
        httpx.Client, "send", lambda *a, **kw: pytest.fail("External HTTP disabled")
    )
    for key, value in {
        "PYTHON_DOTENV_DISABLED": "1",
        "SCOUT_ADZUNA_MODEL_TRANSFER": "0",
        "SCOUT_ASSESSMENT_MODE": "0",
        "ADZUNA_APP_ID": "test",
        "ADZUNA_APP_KEY": "test",
        "GEMINI_API_KEY": "test",
        "ADZUNA_COUNTRIES": "gb,in,us",
    }.items():
        monkeypatch.setenv(key, value)


def posting(text, **fields):
    return Posting(
        posting_id="1",
        source_id="1",
        title="Junior Data Analyst",
        description=text,
        contract_time="full_time",
        **fields,
    )


@pytest.mark.parametrize(
    "schedule,hours",
    [
        ("Hours per week: 32.5", 32.5),
        ("Weekly hours: 32", 32),
        ("Hours: 32/wk", 32),
        ("Schedule: 32 hours per week", 32),
        ("38.5-hour work week", 38.5),
        ("32 hours each week", 32),
        ("weekly hours are 32 to 40", None),
        ("Hours: 32-40 per week", None),
        ("Hours: 32 per week minimum", None),
        ("hours per week: 30 or 35", None),
        ("thirty hours per week", None),
        ("30 hrs/wk on average", None),
        ("40 h/wk plus 8 hours", None),
        ("hours: thirty per week", None),
        ("workweek: 35", None),
        ("Hours: 40.00", None),
        ("40 hours/week Hours: Monday-Friday, 8am - 5pm", 40),
        ("Hours: Monday-Friday, 8am - 5pm", None),
        ("35 hrs/week Schedule: Monday-Friday, 3 hours extra", None),
        ("3 days/week", None),
        ("hours: 30 per week, 40 in winter", None),
    ],
)
def test_schedule_variations(schedule, hours):
    p = posting("Hourly rate: $50/hour. " + schedule)
    pay = observe_pay(p, local_review(SCOPE, p), "us")
    assert pay.disclosed and not pay.assumed_hours
    assert pay.annual == (hours * 52 * 50 if hours else None)


@pytest.mark.parametrize(
    "text,bounds",
    [
        ("Starting annual base salary is $95k", (95000, None)),
        ("Maximum base salary of $80k per year", (None, 80000)),
        ("Salary: $80k+ per annum", (80000, None)),
        ("Salary: $80k per year or more", (80000, None)),
        ("Salary: $75,000 per year maximum", (None, 75000)),
        ("Annual pay $90k or $110k", None),
        ("Annual salary: $95k in TX or $120k in CA", None),
        ("Salary: $95k per year (or $120k per year)", None),
        ("Salary: $95,000 per annum, rising to $125,000 per annum", None),
        ("Base salary: $100k/year or $110k/year", None),
    ],
)
def test_provider_cannot_override_bounds_or_conflicts(text, bounds):
    p = posting(
        text,
        salary_min=95000,
        salary_max=95000,
        salary_period="annual",
        salary_predicted=False,
        salary_currency="USD",
    )
    claim = explicit_pay(text, "us")
    if bounds:
        assert (claim[0].low, claim[0].high) == bounds
    else:
        assert claim is None
    observed = observe_pay(p, local_review(SCOPE, p), "us")
    assert observed.disclosed and observed.annual is None
    assert observed.reason == ("one_sided" if bounds else "conflicting_pay_claims")


@pytest.mark.parametrize(
    "text,amount",
    [
        ("Annual salary: $85,000 plus a $5,000 bonus", 85000),
        ("Monthly salary: $6000 + bonus", 72000),
        ("Annual salary: $80k - $100k", 90000),
        ("Base salary: $80k/year and $5k bonus", 80000),
    ],
)
def test_independent_base_amount(text, amount):
    p = posting(text)
    assert observe_pay(p, local_review(SCOPE, p), "us").annual == amount


@pytest.mark.parametrize(
    "description,expected",
    [
        ("SQL is essential for applicants.", "required"),
        ("SQL is required for our customers.", "mentioned"),
        ("The team must know SQL.", "mentioned"),
        ("SQL is mandatory for senior roles.", "mentioned"),
        ("Knowledge of SQL is advantageous.", "preferred"),
        ("SQL is not advantageous.", "mentioned"),
        ("For senior candidates only, SQL is mandatory.", "mentioned"),
        ("SQL is a bonus.", "preferred"),
        ("We need SQL experience.", "required"),
        ("Prior SQL knowledge is a benefit.", "preferred"),
        ("SQL is required by the client for this position.", "required"),
        ("SQL is required for junior roles.", "required"),
    ],
)
def test_owner_and_level(description, expected):
    p = posting(description)
    quote = description.removesuffix(".").partition(" for ")[0]
    model = Extraction(
        posting_id="1",
        relevant=True,
        skills=[SkillMention(label="SQL", quote=quote, requirement="required")],
    )
    for review in (local_review(SCOPE, p), ground_review(model, p, "us")):
        assert (
            next(skill for skill in review.skills if skill.label == "SQL").requirement == expected
        )


@pytest.mark.parametrize(
    "request_text,location,code,days,currency",
    [
        ("in Austin TX last 2 wks", "Austin, Texas", "us", 14, None),
        ("in Austin (TX), 2 weeks", "Austin, Texas", "us", 14, None),
        ("in London (UK), compensation in USD", "London", "gb", None, "USD"),
        ("in London [UK], report all salaries in INR", "London", "gb", None, "INR"),
        ("in Seattle WA, salary in Canadian dollars", "Seattle, Washington", "us", None, "CAD"),
        ("in Portland ME, please use EUR", "Portland, Maine", "us", None, "EUR"),
    ],
)
def test_local_jurisdiction_and_filters(request_text, location, code, days, currency):
    result = catalog_intake({"request": "Data Analyst " + request_text, "exchanges": []}).payload[
        "scope"
    ]
    assert (
        result
        == HiringRequest(
            role="Data Analyst", location=location, country=code, days=days, currency=currency
        ).model_dump()
    )


def test_uncertain_answer_then_explicit_city(tmp_path):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas", review_search_plan=True)
        r = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "surprise me"})
        assert r.stage == "clarify_interrupt"
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "Round Rock TX"})
        assert r.stage == "search_plan_interrupt" and r.scope.location == "Round Rock, Texas"
        assert r.progress_counts["jobs_calls"] == 0


@pytest.mark.parametrize("message", ["Data Analyst in London (UK)", "Data Analyst in London [UK]"])
def test_model_cannot_replace_city_with_country(tmp_path, monkeypatch, message):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposal = SCOPE.model_copy(update={"country": "gb", "location": "United Kingdom"})
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposal.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(message)
        assert r.stage == "clarify_interrupt" and r.progress_counts["jobs_calls"] == 0


def test_edited_market_keeps_filter_spans_and_stops_at_window(tmp_path, monkeypatch):
    requests = []

    def fetch(self, query, page):
        requests.append((query.location, query.days))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start(
            "Data Analyst in Austin TX, last 2 wks, please use EUR", review_search_plan=True
        )
        edit = app.review_plan(
            r.run_id, r.interrupt_id, EditPlanScope(action="edit_scope", location="Portland ME")
        )
        assert edit.scope.days == 14 and edit.scope.currency == "EUR" and not requests
        app.review_plan(r.run_id, edit.interrupt_id, ApprovePlan(action="approve"))
        assert len(requests) > 1 and set(requests) == {("Portland, Maine", 14)}
        notes = json.loads(app.export(r.run_id, "json"))["run_notes"]
        assert notes["filter_evidence"] == {"days": "last 2 wks", "currency": "please use EUR"}
        assert "last 2 wks" in app.export(r.run_id, "md")


def test_competing_pay_sources_reconcile_with_saved_answers(tmp_path, monkeypatch):
    def fetch(self, query, page):
        ads = [
            Adzuna._parse(
                {
                    "id": str(i),
                    "title": "Data Analyst",
                    "company": {"display_name": f"Employer {i}"},
                    "location": {"area": ["United States", "Texas", "Austin"]},
                    "contract_time": "full_time",
                    "description": (
                        "Hourly rate: $50/hr. Hours: 30 per week."
                        if i < 5
                        else "Annual pay $90k or $110k"
                        if i == 5
                        else "Maximum salary: $95,000 per year."
                    ),
                },
                "us",
            )
            for i in range(7)
        ]
        return ProviderPage(postings=ads, returned_rows=len(ads), exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True, limits=Limits(target=7)) as app:
        results = [app.brief(app.start("Data Analyst, Austin, Texas").run_id) for _ in range(2)]
        b = results[0]
        assert (
            b.run_notes.counts["disclosed_pay_ads"] == 7
            and b.run_notes.counts["comparable_pay_ads"] == 5
        )
        assert b.recommendations.salary_band.low == b.recommendations.salary_band.high == 78000
        answer = BriefAssistant().answer(b, "What is the median salary?", use_ai=False)
        assert "pay_median" in answer.finding_ids
        assert compare_briefs(*results).median_difference is None
        assert "78,000" in app.export(b.run_id, "md") and "104,000" not in app.export(
            b.run_id, "md"
        )
