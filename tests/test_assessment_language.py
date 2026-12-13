"""Language, intake and publication regressions from the a96ff5e audit. No network or real provider requests."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.api import create_app
from scout.config import Limits
from scout.contracts import (
    HiringRequest,
    Posting,
    ProviderPage,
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
    "text,want",
    [
        ("Full-time. Hourly rate: $50 per hour. 30 h/wk.", 78000),
        ("Hourly rate: $50 per hour. 30 hours per week. Full-time.", 78000),
        ("Full-time. Hourly rate: $50 per hour. 30 hours per month.", None),
        ("Full-time. Hourly rate: $50 per hour. Hours: 30 per week.", 78000),
        ("Full-time. Hourly rate: $50 per hour. 30-hour week.", 78000),
        ("Full-time. Hourly rate: $50 per hour. 30 to 35 h/wk.", None),
        ("Base salary: $80,000 to $100,000 per year.", 90000),
        ("Base salary: $85,000 per year plus bonus.", 85000),
        ("Base salary: $90,000 per year plus $10,000 annual bonus.", 90000),
        ("Base salary: $90,000 per year. Bonus: $10,000 per year.", 90000),
        ("Salary: $90,000 per year or $95,000 per year depending on location.", None),
        ("Annual salary: $80,000+. Negotiable.", None),
        ("Salary: $80,000 per year and up.", None),
        ("Minimum salary: $80,000 per year.", None),
        ("Maximum salary: $80,000 per year.", None),
        ("Starting salary: $80,000 per year.", None),
        ("Salary: up to $80,000 per year.", None),
        ("Monthly salary: $6,000.", 72000),
        ("Base salary: $6,000 per month.", 72000),
        ("Annual training allowance: $3,000 per year.", None),
        ("Annual bonus: $7,000 per year.", None),
        ("You will manage a budget of $300,000 per year.", None),
        ("The team manages $120,000 per year in advertising spend.", None),
        ("Full time. Salary: $80,000 per year. Contract lasts six months.", 80000),
    ],
)
def test_pay_safety(text, want):
    p = ad(text)
    o = observe_pay(p, local_review(scope, p), "us")
    assert o.annual == want, (text, want, o.annual)


@pytest.mark.parametrize(
    "words,want",
    [
        ("SQL is preferred, not required.", ["SQL"]),
        ("SQL knowledge is required for this position.", ["SQL"]),
        ("No experience in Python is necessary.", []),
        ("You do not need to know Python.", []),
        ("Python is required for the senior role only. This is a junior role.", []),
        ("SQL is required for the client, not the candidate.", []),
        ("Familiarity with SQL is preferred.", ["SQL"]),
        ("SQL is a plus but not essential.", ["SQL"]),
        ("SQL is required, but Python is not.", ["SQL"]),
        ("Skills required: Python, SQL, and Excel.", ["Python", "SQL", "Microsoft Excel"]),
        ("Basic SQL skills are essential.", ["SQL"]),
        ("Python is a nice-to-have.", ["Python"]),
        ("2 years of SQL experience required.", ["SQL"]),
        ("We require proficiency in SQL and Python.", ["SQL", "Python"]),
        ("Strong knowledge of Python is required.", ["Python"]),
        ("Postgres is a plus. PostgreSQL required.", ["PostgreSQL"]),
        ("SQL and Power BI are essential.", ["SQL", "Power BI"]),
        ("Python is required only if you transfer to the data team.", []),
        ("Experience with SQL would be advantageous.", ["SQL"]),
        ("SQL is necessary for the role.", ["SQL"]),
    ],
)
def test_skill(words, want):
    p = ad(words)
    r = local_review(scope, p)
    m = analyse_market(scope, [(p, r)], at=datetime.now(UTC), window_days=30, incomplete=False)
    assert sorted(m.recommendations.skills) == sorted(want), (words, want, m.recommendations.skills)


@pytest.mark.parametrize(
    "extra,field,value",
    [
        ("remote only", "work_mode", "remote"),
        ("100% WFH", "work_mode", "remote"),
        ("in office only", "work_mode", "onsite"),
        ("work from home is not allowed", "work_mode", "onsite"),
        ("must be office based", "work_mode", "onsite"),
        ("compensation in USD", "currency", "USD"),
        ("please use EUR", "currency", "EUR"),
        ("report all salaries in INR", "currency", "INR"),
        ("show pay in GBP", "currency", "GBP"),
        ("salary in Canadian dollars", "currency", "CAD"),
        ("past 48 hours", "days", 2),
        ("last 72 hours", "days", 3),
        ("last seven days", "days", 7),
        ("last 2 wks", "days", 14),
        ("postings from yesterday only", "days", 1),
        ("past 30 days", "days", 30),
        ("only jobs posted today", "days", 1),
        ("past 2 weeks", "days", 14),
        ("entry level only", "seniority", "junior"),
        ("no experience required", "seniority", "junior"),
        ("mid-level", "seniority", "mid"),
    ],
)
def test_model_constraint(tmp_path, monkeypatch, extra, field, value):

    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposed = scope.model_copy(update={field: value})
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + extra, review_search_plan=True)
        if extra in {
            "postings from yesterday only",
            "only jobs posted today",
            "no experience required",
            "work from home is not allowed",
        }:
            assert r.stage == "clarify_interrupt" and r.progress_counts["jobs_calls"] == 0
        else:
            assert r.stage == "search_plan_interrupt" and getattr(r.scope, field) == value


@pytest.mark.parametrize(
    "answer",
    [
        "Austin",
        "Austin, TX",
        "statewide",
        "not sure",
        "anywhere",
        "I'm not sure",
        "I have no idea",
        "does not matter",
        "no idea",
        "any city in Texas",
        "somewhere in Texas",
        "whatever works",
        "I don't mind",
    ],
)
def test_location(tmp_path, answer):
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas", review_search_plan=True)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: answer})
        if answer.startswith("Austin"):
            assert r.scope.location == "Austin, Texas"
        elif answer == "statewide":
            assert r.scope.location == "Texas"
        else:
            assert r.stage == "clarify_interrupt" or r.scope.location == "Texas", (
                answer,
                r.scope.location,
            )


@pytest.mark.parametrize(
    "text,city,country",
    [
        ("Data Analyst, Austin, Texas", "Austin, Minnesota", "us"),
        ("Data Analyst in Springfield, Illinois", "Springfield, Missouri", "us"),
        ("Data Analyst in Portland ME", "Portland", "us"),
        ("Data Analyst in Portland, ME", "Portland", "us"),
        ("Data Analyst in London, England", "London", "us"),
        ("Data Analyst, London, UK", "London", "gb"),
        ("Data Analyst in London (UK)", "London", "us"),
        ("Data Analyst in London, United Kingdom", "London", "us"),
        ("Data Analyst in Austin TX", "Austin", "us"),
        ("Data Analyst in Paris, France", "Paris", "us"),
        ("Data Analyst, Bengaluru, India", "Bengaluru", "us"),
        ("Data Analyst, Seattle, WA", "Seattle, Washington", "us"),
    ],
)
def test_reject_jurisdiction_mismatch(tmp_path, monkeypatch, text, city, country):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposed = HiringRequest(role="Data Analyst", location=city, country=country)
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(text, review_search_plan=True)
        if country == "gb" or city == "Seattle, Washington":
            assert r.stage == "search_plan_interrupt" and r.scope == proposed
        else:
            assert r.stage == "clarify_interrupt" or r.scope != proposed, (
                text,
                r.scope.location,
                r.scope.country,
            )


@pytest.mark.parametrize(
    "words,want",
    [
        ("Full-time. Hourly rate: $50 per hour. Hours: 30 per week.", 78000),
        ("Full-time. Hourly rate: $50 per hour. 30 h/wk.", 78000),
        ("Minimum salary: $80,000 per year.", None),
        ("Salary: $90,000 per year or $95,000 per year depending on location.", None),
        ("Base salary: $80,000 to $100,000 per year.", 90000),
    ],
)
def test_published(tmp_path, monkeypatch, words, want):
    def fetch(self, query, page):
        ads = [
            Adzuna._parse(
                {
                    "id": str(i),
                    "title": "Data Analyst",
                    "company": {"display_name": "Org " + str(i)},
                    "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                    "contract_time": "full_time",
                    "description": words,
                },
                "us",
            )
            for i in range(5)
        ]
        return ProviderPage(postings=ads, returned_rows=5, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True, limits=Limits(target=5)) as app:
        r = app.start("Data Analyst, Austin, Texas")
        b = json.loads(app.export(r.run_id, "json"))
        med = next(i for i in b["insights"] if i["id"] == "pay_median")
        lines = [s for s in app.export(r.run_id, "md").splitlines() if "band" in s.lower()]
        assert med["value"] == want
        assert b["run_notes"]["counts"]["disclosed_pay_ads"] == 5
        if want is None:
            assert any("Insufficient sample" in line for line in lines)
        else:
            assert any(f"{want:,.0f}" in line for line in lines)
        if want is None:
            assert b["recommendations"]["salary_band"] is None


@pytest.mark.parametrize("reply", ["no idea", "I don't mind", "not sure", "Austin"])
def test_resume_scope(tmp_path, monkeypatch, reply):
    calls = []

    def fetch(self, query, page):
        calls.append(query.location)
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas")
        assert not calls
    with open_runtime(tmp_path, live=True, search=True) as app:
        app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: reply})
        if reply == "Austin":
            assert calls and set(calls) == {"Austin, Texas"}
        else:
            assert not calls


@pytest.mark.parametrize(
    "text,city,country,days,expected_currency",
    [
        ("Data Analyst in London (UK)", "London", "us", None, None),
        ("Data Analyst, London, UK", "London", "us", None, None),
        ("Data Analyst in Austin TX", "Austin", "us", None, None),
        ("Data Analyst, Austin, Texas, last 2 wks", "Austin, Texas", "us", 14, None),
        (
            "Data Analyst, Austin, Texas, report all salaries in INR",
            "Austin, Texas",
            "us",
            None,
            "INR",
        ),
        ("Data Analyst, Austin, Texas, salary in INR", "Austin, Texas", "us", None, "INR"),
    ],
)
def test_dispatch(tmp_path, monkeypatch, text, city, country, days, expected_currency):
    calls = []
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    proposed = HiringRequest(
        role="Data Analyst", location=city, country=country, currency=expected_currency, days=days
    )

    def fetch(self, query, page):
        calls.append((query.country, query.location, query.days))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": proposed.model_dump()})
    )
    monkeypatch.setattr(
        ChatModels,
        "select",
        lambda self, payload: ModelResult(
            [{"name": "search_jobs", "arguments": payload["approved_queries"][0]}]
        ),
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(text)
        if days:
            assert calls and all(c[2] <= days for c in calls)
        elif expected_currency:
            assert calls and r.scope.currency == expected_currency
        else:
            assert not calls


@pytest.mark.parametrize(
    "words,want",
    [
        ("SQL is required for the client, not the candidate.", []),
        ("Python is required for the senior role only. This is a junior role.", []),
        ("SQL is necessary for the role.", ["SQL"]),
        ("SQL preferred. Python required.", ["Python", "SQL"]),
    ],
)
def test_exported_skill(tmp_path, monkeypatch, words, want):
    def fetch(self, query, page):
        p = Adzuna._parse(
            {
                "id": "1",
                "title": "Junior Data Analyst",
                "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                "description": words,
            },
            "us",
        )
        return ProviderPage(postings=[p], returned_rows=1, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True, limits=Limits(target=1)) as app:
        r = app.start("Junior Data Analyst, Austin, Texas")
        b = json.loads(app.export(r.run_id, "json"))
        assert sorted(b["recommendations"]["skills"]) == sorted(want)


@pytest.mark.parametrize(
    "words,want_pay,want_skills",
    [
        (
            "Full-time. Hourly rate: $50 per hour. Hours: 30 per week. SQL is required for the client, not the candidate.",
            78000,
            [],
        ),
        ("Minimum salary: $80,000 per year. SQL is necessary for the role.", None, ["SQL"]),
        ("Full-time. Hourly rate: $50 per hour. 30 h/wk. SQL required.", 78000, ["SQL"]),
    ],
)
def test_model_export(tmp_path, monkeypatch, words, want_pay, want_skills):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")

    def fetch(self, query, page):
        ads = [
            Adzuna._parse(
                {
                    "id": str(i),
                    "title": "Data Analyst",
                    "company": {"display_name": "Org " + str(i)},
                    "location": {"area": ["United States", "Texas", "Travis County", "Austin"]},
                    "contract_time": "full_time",
                    "description": words,
                },
                "us",
            )
            for i in range(5)
        ]
        return ProviderPage(postings=ads, returned_rows=5, exhausted=True)

    def review(self, payload):
        records = []
        for p in payload["postings"]:
            skills = (
                [{"label": "SQL", "quote": words[words.index("SQL") :], "requirement": "required"}]
                if want_skills
                else []
            )
            records.append(
                {
                    "posting_id": p["posting_id"],
                    "relevant": True,
                    "skills": skills,
                    "pay_quote": None,
                }
            )
        return ModelResult({"records": records})

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    monkeypatch.setattr(ChatModels, "intake", lambda *_: ModelResult({"scope": scope.model_dump()}))
    monkeypatch.setattr(
        ChatModels,
        "select",
        lambda self, payload: ModelResult(
            [{"name": "search_jobs", "arguments": payload["approved_queries"][0]}]
        ),
    )
    monkeypatch.setattr(ChatModels, "extract", review)
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=5)
    ) as app:
        r = app.start("Data Analyst, Austin, Texas")
        b = json.loads(app.export(r.run_id, "json"))
        assert b["run_notes"]["counts"]["model_review_calls_ok"] > 0
        med = next(i for i in b["insights"] if i["id"] == "pay_median")["value"]
        skills = b["recommendations"]["skills"]
        md = app.export(r.run_id, "md")
    path = "/api/v1/live/runs/" + r.run_id
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get(path + "/brief").json() == b
        assert client.get(path + "/export/md").content == md.encode()
        assert client.get(path + "/export/json").json() == b
        detail = client.get(path + "/evidence/pay_disclosure").json()["postings"]
        assert len(detail) == 5
        assert {item["pay"]["annual_midpoint"] for item in detail} == {want_pay}
        assert {item["pay"]["comparable"] for item in detail} == {want_pay is not None}
        if want_pay is None:
            assert "Insufficient sample" in md
        else:
            assert f"{want_pay:,.0f}" in md
    assert (med, skills) == (want_pay, want_skills)
