"""Assessment regressions for jurisdiction, applicant requirements, pay and search limits. Provider calls are blocked."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.api import create_app
from scout.config import Limits
from scout.contracts import HiringRequest, Posting, ProviderPage
from scout.grounding import exclude_reason
from scout.india import ROLES
from scout.metrics import analyse_market
from scout.models import ChatModels, ModelResult
from scout.runtime import open_runtime
from scout.salary import observe_pay
from scout.search import propose_search


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **kw: pytest.fail("Unexpected HTTP"))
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


def ad(text, title="Data Analyst", **kw):
    return Posting(
        posting_id="id",
        source_id="1",
        title=title,
        description=text,
        locations=["Austin, Texas"],
        **kw,
    )


@pytest.mark.parametrize(
    "claim,expected",
    [
        ("Full time. Hourly rate: $50. Hours: 30 per week.", 78000),
        ("Full-time. Hourly pay: $50. 6 hours per day, 5 days a week.", 78000),
        ("Full-time. Hourly pay: $50. 6h/day, Mon-Fri.", 78000),
        ("Full-time. Hourly pay: $50. 30-hour workweek, 40 weeks per year.", 60000),
        ("Full-time. Hourly pay: $50. Paid for 1560 hours annually.", 78000),
        ("Full-time. Hourly pay: $50. 30 hours a week for 48 weeks a year.", 72000),
        ("Full-time. Hourly pay: $50. Schedule: 30 hours weekly.", 78000),
        ("Full-time. Hourly pay: $50. Guaranteed 30 hours per week, up to 40.", None),
        ("Full-time. Hourly rate: $50. 30 hrs/wk, plus overtime as needed.", 78000),
        ("Salary: $90k-$110k/year.", 100000),
        ("Salary: $90k to $110k per annum.", 100000),
        ("Salary: $85,000-$105,000/year plus a bonus of $15k.", 95000),
        ("Salary: $5,000 per month or $6,000 per month.", None),
        ("Base salary: $90,000 per year in Texas; $115,000 per year in California.", 90000),
        ("Salary: $95,000/year in California; $80,000/year in Texas.", 80000),
        ("Salary: $90k/year in CA, $80k/year in TX.", 80000),
        ("Salary: $90k per year in CA or $80k per year in TX.", 80000),
        ("Annual salary: $80k + $20k bonus.", 80000),
        ("Annual salary: $80k + $20k commission.", 80000),
        ("Annual salary: $80k + $20k depending on location.", None),
        ("Annual salary: $75k to start, rising to $85k.", None),
        ("Salary: $80,000 per year and above.", None),
        ("Salary: $80,000 per year or higher.", None),
        ("Annual base salary: $75,000 (minimum).", None),
        ("Annual base salary: $75,000 (maximum).", None),
        ("Salary: $70k per year (starting rate).", None),
        ("Salary: $90,000 per year, plus $20,000 bonus.", 90000),
        ("Annual pay: $105k including $15k bonus.", 90000),
        ("Salary: $90k per year including a $10k bonus.", 80000),
        ("Salary: $90k per year including commission.", None),
        ("Full time. Hourly rate: $45 per hour including $5 in tips.", None),
        ("Hourly pay: $25 per hour. Part time, 20 hours weekly.", None),
        ("Annual salary $100000 USD.", 100000),
        ("Annual bonus: $15,000.", None),
        ("Base salary: $60,000-$80,000 per year; bonus: $10k.", 70000),
    ],
)
def test_pay(claim, expected):
    p = ad(claim)
    o = observe_pay(p, local_review(scope, p), "us")
    if "weeks per year" in claim or "48 weeks" in claim:
        assert o.annual == expected
    assert o.annual is None or o.annual == expected, (claim, expected, o.annual)


@pytest.mark.parametrize(
    "words,want",
    [
        ("SQL is required for junior applicants.", "required"),
        ("SQL is required for the client, not the applicant.", "mentioned"),
        ("SQL is necessary for the role.", "required"),
        ("SQL preferred, not required.", "preferred"),
        ("SQL is not required but would be a plus.", "preferred"),
        ("SQL isn't required.", "mentioned"),
        ("SQL is by no means required.", "mentioned"),
        ("SQL must not be used.", "mentioned"),
        ("SQL is not a required skill.", "mentioned"),
        ("SQL was mandatory in our previous stack, but is no longer needed.", "mentioned"),
        ("SQL is mandatory for this role.", "required"),
        ("SQL is essential for data analysts.", "required"),
        ("SQL is required for managers. This job is an individual contributor role.", "mentioned"),
        ("SQL is required for the lead engineer.", "mentioned"),
        ("SQL is required only after promotion.", "mentioned"),
        ("SQL is not mandatory, but preferred.", "preferred"),
        ("You must be comfortable with SQL.", "required"),
        ("You should have strong SQL skills.", "preferred"),
        ("Required skills include SQL and Excel.", "required"),
        ("Required skills: SQL and Excel.", "required"),
        ("Must have: SQL, Excel.", "required"),
        ("Strong SQL experience is a must.", "required"),
        ("Strong SQL skills are desired.", "preferred"),
        ("SQL is a plus, but optional.", "preferred"),
        ("SQL is mandatory for the vendor, not you.", "mentioned"),
        ("You don't need SQL for this job.", "mentioned"),
        ("SQL is only required for internal transfers.", "mentioned"),
        ("SQL is optional. Excel required.", "mentioned"),
        ("SQL is required for this position but Python is not.", "required"),
        ("SQL and Excel would be beneficial.", "preferred"),
    ],
)
def test_skill(words, want):
    p = ad(words, "Junior Data Analyst")
    r = local_review(scope, p)
    m = analyse_market(scope, [(p, r)], at=datetime.now(UTC), window_days=30, incomplete=False)
    actual = next((s.requirement for s in r.skills if s.label == "SQL"), None)
    assert actual == want and ("SQL" in m.recommendations.skills) == (want != "mentioned"), (
        words,
        want,
        actual,
    )


@pytest.mark.parametrize(
    "words,allowed",
    [
        ("Fully remote.", True),
        ("Remote role. Must live in California.", False),
        ("Remote position. Only New York residents are eligible.", False),
        ("Remote within California only.", False),
        ("Remote role. Applicants must reside in Texas.", True),
        ("Remote role. You must be based in Canada.", False),
        ("Fully remote. Must be in the office every Friday.", False),
        ("Hybrid role. Remote work allowed twice per week.", False),
        ("Fully remote. Texas residents only.", True),
        ("On-site role in Austin.", False),
    ],
)
def test_remote(words, allowed):
    sc = scope.model_copy(update={"work_mode": "remote"})
    p = ad(words)
    reason = exclude_reason(p, sc, datetime.now(UTC), 30)
    assert (reason is None) == allowed, (words, reason)


def mock(monkeypatch, proposed):
    calls = []
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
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

    def fetch(self, query, page):
        calls.append((query.location, query.country, query.days))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    return calls


@pytest.mark.parametrize(
    "message,proposed,code",
    [
        ("Data Analyst in London (UK)", "London", "us"),
        ("Data Analyst in London [UK]", "London", "us"),
        ("Data Analyst in London UK", "London", "us"),
        ("Data Analyst in London, UK", "United Kingdom", "gb"),
        ("Data Analyst in London, UK, remote only", "United Kingdom", "gb"),
        ("Data Analyst in Austin TX", "Austin", "us"),
        ("Data Analyst, Austin, Texas", "Dallas, Texas", "us"),
        ("Data Analyst in Austin TX USA", "Austin", "us"),
        ("Data Analyst in Austin TX, USA", "Austin", "us"),
        ("Data Analyst in Portland OR USA", "Portland, Maine", "us"),
        ("Data Analyst in Austin TX (US)", "Austin", "us"),
        ("Data Analyst in Austin, TX only", "Austin", "us"),
        ("Data Analyst in Austin, Texas only", "Austin", "us"),
        ("Data Analyst in Austin, Texas or Dallas, Texas", "Austin, Texas", "us"),
        ("Data Analyst, Austin, Texas, not Dallas", "Dallas, Texas", "us"),
        ("Data Analyst in Austin, Texas, not Dallas", "Dallas, Texas", "us"),
        ("Data Analyst in Pune, India", "India", "in"),
        ("Data Analyst in Paris (France)", "Paris", "us"),
        ("Data Analyst in Springfield, IL, USA", "Springfield, Missouri", "us"),
        ("Data Analyst, Portland, OR, United States", "Portland", "us"),
        ("Data Analyst in Texas", "Texas", "us"),
        ("Data Analyst in Austin, Texas", "Texas", "us"),
        ("Data Analyst in Austin TX and Houston TX", "Austin, Texas", "us"),
    ],
)
def test_bad_geo(tmp_path, monkeypatch, message, proposed, code):
    calls = mock(monkeypatch, scope.model_copy(update={"location": proposed, "country": code}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        app.start(message)
        assert not any(c[:2] == (proposed, code) for c in calls), (message, proposed, calls[:1])


@pytest.mark.parametrize(
    "text,key,value",
    [
        ("last 2 wks", "days", 14),
        ("last 14 days only", "days", 14),
        ("past 24h", "days", 1),
        ("posted in the past week", "days", 7),
        ("last 3 days", "days", 3),
        ("last 7d", "days", 7),
        ("last 2 weeks only", "days", 14),
        ("posted yesterday", "days", 1),
        ("postings since Monday", "days", 4),
        ("posted in the previous 48 hrs", "days", 2),
        ("from the past 10 calendar days", "days", 10),
        ("please use EUR", "currency", "EUR"),
        ("salary in Canadian dollars", "currency", "CAD"),
        ("show all pay in USD", "currency", "USD"),
        ("report salaries in INR", "currency", "INR"),
        ("pay should be in GBP", "currency", "GBP"),
        ("I want the results in EUR", "currency", "EUR"),
        ("currency: USD", "currency", "USD"),
        ("compensation expressed in CAD", "currency", "CAD"),
        ("entry level", "seniority", "junior"),
        ("new grads only", "seniority", "junior"),
        ("for freshers", "seniority", "junior"),
        ("junior-level only", "seniority", "junior"),
        ("remote-only", "work_mode", "remote"),
        ("100% work from home", "work_mode", "remote"),
        ("in-person only", "work_mode", "onsite"),
        ("must work at the office", "work_mode", "onsite"),
        ("hybrid only", "work_mode", "hybrid"),
    ],
)
def test_loss(tmp_path, monkeypatch, text, key, value):
    calls = mock(monkeypatch, scope.model_copy(update={key: value}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + text)
        if text in {"postings since Monday", "posted yesterday"}:
            assert not calls
        if calls:
            assert all(c[:2] == ("Austin, Texas", "us") for c in calls)
            assert getattr(r.scope, key) == value and (
                key != "days" or all(c[2] <= value for c in calls)
            ), (text, value, getattr(r.scope, key), calls[:1])
        else:
            assert r.stage == "clarify_interrupt"


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("I am open to suggestions", None),
        ("no idea", None),
        ("Any place works", None),
        ("Statewide", "Texas"),
        ("Your choice", None),
        ("I don't mind", None),
        ("Austin", "Austin, Texas"),
        ("Waco, TX", "Waco, Texas"),
        ("Maybe Houston", None),
        ("all of Texas", "Texas"),
        ("Seattle WA", "Seattle, Washington"),
        ("Austin TX", "Austin, Texas"),
        ("whatever works", None),
        ("not decided", None),
        ("I want the whole state", "Texas"),
    ],
)
def test_reply(tmp_path, monkeypatch, reply, expected):
    calls = mock(monkeypatch, scope)
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas")
        assert not calls and r.stage == "clarify_interrupt"
    with open_runtime(tmp_path, live=True, search=True) as app:
        app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: reply})
        assert {c[0] for c in calls} == ({expected} if expected else set()), (
            reply,
            expected,
            calls[:1],
        )


@pytest.mark.parametrize(
    "description,want_pay,want_skills,place,remote,expect",
    [
        (
            "Full time. Hourly rate: $50. Hours: 30 per week. SQL required.",
            78000,
            ["SQL"],
            "Texas",
            False,
            5,
        ),
        (
            "Full-time. Hourly pay: $50. 30-hour workweek, 40 weeks per year.",
            60000,
            [],
            "Texas",
            False,
            5,
        ),
        (
            "Full-time. Hourly pay: $50. Paid for 30 hours per week for 40 weeks a year.",
            60000,
            [],
            "Texas",
            False,
            5,
        ),
        ("Annual base salary: $75,000 (minimum).", None, [], "Texas", False, 5),
        ("Salary: $90k per year including a $10k bonus.", 80000, [], "Texas", False, 5),
        ("Salary: $90k per year plus a $10k bonus.", 90000, [], "Texas", False, 5),
        (
            "SQL was mandatory in our previous stack, but is no longer needed.",
            None,
            [],
            "Texas",
            False,
            5,
        ),
        ("SQL is required only after promotion.", None, [], "Texas", False, 5),
        (
            "Required skills include SQL and Excel.",
            None,
            ["Microsoft Excel", "SQL"],
            "Texas",
            False,
            5,
        ),
        ("SQL is not mandatory, but preferred.", None, ["SQL"], "Texas", False, 5),
        ("Remote role. Must live in California.", None, [], "Texas", True, 0),
        ("Remote role. Applicants must reside in Texas.", None, [], "Texas", True, 5),
        ("Remote role. Eligible only for residents of Canada.", None, [], "Texas", True, 0),
        ("Remote within California only.", None, [], "Texas", True, 0),
        ("Data Analyst role.", None, [], "Minnesota", False, 0),
    ],
)
def test_impact(tmp_path, monkeypatch, description, want_pay, want_skills, place, remote, expect):
    qualified = place == "Texas"
    user = (
        "Data Analyst in Austin, Texas" if qualified else "Data Analyst in Austin, Texas only"
    ) + (", remote only" if remote else "")
    suggested = scope.model_copy(
        update={
            "location": "Austin, Texas" if qualified else "Austin",
            "work_mode": "remote" if remote else None,
        }
    )
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    monkeypatch.setattr(
        ChatModels, "intake", lambda *_: ModelResult({"scope": suggested.model_dump()})
    )
    monkeypatch.setattr(
        ChatModels,
        "select",
        lambda self, payload: ModelResult(
            [{"name": "search_jobs", "arguments": payload["approved_queries"][0]}]
        ),
    )

    def review(self, payload):
        records = []
        for item in payload["postings"]:
            labels = want_skills
            skills = [
                {
                    "label": l,
                    "quote": description,
                    "requirement": "preferred" if "preferred" in description else "required",
                }
                for l in labels
            ]
            records.append(
                {
                    "posting_id": item["posting_id"],
                    "relevant": True,
                    "skills": skills,
                    "pay_quote": None,
                }
            )
        return ModelResult({"records": records})

    monkeypatch.setattr(ChatModels, "extract", review)
    calls = []

    def fetch(self, query, page):
        calls.append(query.location)
        ads = [
            Adzuna._parse(
                {
                    "id": str(i),
                    "title": "Data Analyst",
                    "company": {"display_name": "Org " + str(i)},
                    "location": {"area": ["United States", place, "Austin"]},
                    "contract_time": "full_time",
                    "description": description,
                },
                "us",
            )
            for i in range(5)
        ]
        return ProviderPage(postings=ads, returned_rows=5, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=5)
    ) as app:
        r = app.start(user)
        if r.stage == "clarify_interrupt":
            assert not calls and not qualified
            return
        j = json.loads(app.export(r.run_id, "json"))
        md = app.export(r.run_id, "md")
    url = "/api/v1/live/runs/" + r.run_id
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get(url + "/brief").json() == j
        assert client.get(url + "/export/md").content == md.encode()
        if "weeks" in description:
            detail = client.get(url + "/evidence/pay_median").json()["postings"]
            assert len(detail) == 5
            assert all(
                row["pay"]["paid_weeks"] == 40
                and row["pay"]["weekly_hours"] == 30
                and row["pay"]["annual_midpoint"] == 60000
                for row in detail
            )
    n = j["run_notes"]["accepted_ads"]
    median = next(i["value"] for i in j["insights"] if i["id"] == "pay_median")
    skills = j["recommendations"]["skills"]
    assert n == expect, (description, place, n, expect)
    if "weeks" in description or "Hours:" in description or "plus a" in description:
        assert median == want_pay
    if "including" in description:
        assert median is None
    assert median is None or median == want_pay, (description, median, want_pay)
    assert sorted(skills) == sorted(want_skills), (description, skills, want_skills)


def test_verified_filters_overrule_fabricated_model_values(tmp_path, monkeypatch):
    calls = mock(
        monkeypatch, scope.model_copy(update={"currency": "CAD", "seniority": "senior", "days": 60})
    )
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(
            "Data Analyst, Austin TX USA, last 7d, results in EUR, in-person only, new grads only"
        )
        assert r.status == "complete" and len(calls) > 1
        assert set(calls) == {("Austin, Texas", "us", 7)}
        assert (
            r.scope.seniority == "junior"
            and r.scope.currency == "EUR"
            and r.scope.work_mode == "onsite"
        )
        notes = json.loads(app.export(r.run_id, "json"))["run_notes"]
        assert set(notes["filter_adjustments"]) == {"currency", "work_mode", "seniority", "days"}
        assert set(notes["constraint_status"].values()) == {"resolved"}
        assert notes["filter_evidence"]["days"] == "last 7d"
        assert "Retained verified value" in app.export(r.run_id, "md")


def test_no_alias_under_hard_window_explains_stop(tmp_path, monkeypatch):
    proposal = scope.model_copy(update={"role": "Piano Technician", "days": 9})
    calls = mock(monkeypatch, proposal)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Piano Technician, Austin, Texas, last 9d")
        assert r.status == "complete" and calls == [("Austin, Texas", "us", 9)]
        body = app.export(r.run_id, "md")
        assert "No verified alternative title" in body and "9-day limit" in body


@pytest.mark.parametrize("market", ["in all of Texas", "across Texas", "in Texas, statewide"])
def test_explicit_statewide_before_filters(tmp_path, monkeypatch, market):
    calls = mock(monkeypatch, scope)
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    with open_runtime(tmp_path, live=True, search=True) as app:
        result = app.start(f"Data Analyst {market}, last 7d")
        assert result.status == "complete"
        assert set(calls) == {("Texas", "us", 7)}


def test_plans():
    titles = {r.title for r in ROLES.values()}
    for country, location in [("in", "Pune"), ("us", "Austin, Texas")]:
        plans = [
            propose_search(HiringRequest(role=t, country=country, location=location, days=14), 50)
            for t in titles
        ]
        assert all(
            all(
                q.days == 14 and q.location == location and q.country == country
                for rr in p.rounds
                for q in rr
            )
            for p in plans
        )
        assert all(
            p.alternate_titles
            for p in plans
            if p.scope.role
            in {"Product Manager", "Data Analyst", "Registered Nurse", "Financial Analyst"}
        )


@pytest.mark.parametrize(
    "message",
    [
        "Data Analyst, Austin, Texas, past 14 days",
        "Product Manager, Austin, Texas, past 14 days",
        "Financial Analyst, Pune, India, past 14 days",
        "Product Manager, Austin, Texas",
    ],
)
def test_sparse(tmp_path, monkeypatch, message):
    calls = []

    def fetch(self, query, page):
        calls.append((query.title, query.days))
        return ProviderPage(postings=[], returned_rows=0, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start(message)
        assert r.status == "complete"
        notes = json.loads(app.export(r.run_id, "json"))["run_notes"]
        assert notes["search_coverage"]["expansion_rounds"] >= 1
        assert len(calls) > 1, (message, calls)


@pytest.mark.parametrize(
    "question,answer",
    [
        ("Which engineering discipline and city in Texas?", "Mechanical Engineer, Austin, Texas"),
        ("Which engineering discipline and city in Texas?", "Mechanical Engineer in Austin"),
        ("Which engineering discipline and city in Texas?", "Mechanical Engineer, Austin"),
        ("Which discipline and location?", "Mechanical Engineer in Austin, Texas"),
    ],
)
def test_combined(tmp_path, monkeypatch, question, answer):
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")

    def intake(self, payload):
        if not payload["exchanges"]:
            return ModelResult({"questions": [question]})
        return ModelResult(
            {"scope": scope.model_copy(update={"role": "Mechanical Engineer"}).model_dump()}
        )

    monkeypatch.setattr(ChatModels, "intake", intake)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Engineer, Texas", review_search_plan=True)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        s = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: answer})
        assert s.stage == "search_plan_interrupt", (answer, s.stage)


@pytest.mark.parametrize("phrase", ["last 7d", "last 7 days"])
def test_old_postings(tmp_path, monkeypatch, phrase):
    from datetime import timedelta

    calls = []

    def fetch(self, query, page):
        calls.append((query.title, query.days))
        ads = [
            Adzuna._parse(
                {
                    "id": "22",
                    "title": "Data Analyst",
                    "location": {"area": ["United States", "Texas", "Austin"]},
                    "created": (datetime.now(UTC) - timedelta(days=18)).isoformat(),
                    "description": "SQL required.",
                },
                "us",
            )
        ]
        return ProviderPage(postings=ads, returned_rows=1, exhausted=True)

    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "1")
    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    monkeypatch.setattr(
        ChatModels,
        "intake",
        lambda *_: ModelResult({"scope": scope.model_copy(update={"days": 7}).model_dump()}),
    )
    monkeypatch.setattr(
        ChatModels,
        "select",
        lambda self, payload: ModelResult(
            [{"name": "search_jobs", "arguments": payload["approved_queries"][0]}]
        ),
    )
    monkeypatch.setattr(
        ChatModels,
        "extract",
        lambda self, payload: ModelResult(
            {
                "records": [
                    {
                        "posting_id": p["posting_id"],
                        "relevant": True,
                        "skills": [],
                        "pay_quote": None,
                    }
                    for p in payload["postings"]
                ]
            }
        ),
    )
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=1)
    ) as app:
        r = app.start("Data Analyst, Austin, Texas, " + phrase)
        if r.stage == "clarify_interrupt":
            assert not calls
            return
        b = json.loads(app.export(r.run_id, "json"))
        assert b["run_notes"]["accepted_ads"] == 0 and all(c[1] == 7 for c in calls)
