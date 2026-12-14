"""Pay evidence, scope, and applicant eligibility through the real graph and API. Provider calls are blocked."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.api import create_app
from scout.brief_questions import BriefAssistant
from scout.compare import compare_briefs
from scout.config import Limits
from scout.contracts import ApprovePlan, EditPlanScope, HiringRequest, Posting, ProviderPage
from scout.grounding import exclude_reason
from scout.metrics import analyse_market
from scout.models import ChatModels, ModelResult
from scout.runtime import open_runtime
from scout.salary import observe_pay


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
    "phrase,want",
    [
        ("Full-time. Hourly pay: $38. 32 hours/week for 44 paid weeks.", 53504),
        ("Full time. $38/hour for 32 hours per week. Eight-month contract.", None),
        ("Annual base salary: $118,000 plus a $9,000 bonus.", 118000),
        ("Annual salary: $82,500. This amount includes a $12,500 commission.", None),
        ("Annual salary: $88,000 for Boston. $70,000 for Austin.", None),
        ("Annual base salary: $78,000 or higher.", None),
        ("Annual salary: $115,000-$125,000 based on experience.", 120000),
        ("Full time. Hourly rate: $35. 32 hours/week during the school year.", None),
        ("Full-time. Hourly rate: $50. 30 hours weekly, paid for 40 weeks each year.", 60000),
        ("Full time. Hourly rate: $50. Work 30 hours each week, 40 weeks/year.", 60000),
        ("Full-time. Hourly rate: $50. 30 hours a week for 40 paid weeks.", 60000),
        ("Full time. Hourly rate: $50. 30 hrs/week, 40-week contract.", None),
        ("Full time. Hourly rate: $50. 30 hours/week, school year only.", None),
        ("Full time. Hourly rate: $50. 30 hours/week. Ten-month contract.", None),
        ("Full time. Hourly rate: $50. 30 hours/week. 4 weeks unpaid vacation per year.", None),
        ("Full-time. Hourly rate: $50. 30 hrs/wk, 40-46 weeks per year.", None),
        ("Full time. Hourly pay: $50. 30 hours/week with 8 unpaid weeks each year.", None),
        ("Full time. Hourly rate: $50. Paid work is limited to 1,200 hours per year.", None),
        ("Full time. Hourly rate: $50. 30 hours weekly for six months only.", None),
        ("Full time. Hourly rate: $50. 20 to 30 hours per week.", None),
        ("Full time. Hourly rate: $50. 30 hours per week minimum.", None),
        ("Full time. Hourly rate: $50. 30 hours per week during term time only.", None),
        ("Annual salary: $75,000 plus a $10,000 bonus.", 75000),
        ("Annual salary: $75,000 inc. $10,000 bonus.", None),
        ("Annual salary: $75,000 (includes $10,000 bonus).", None),
        ("Annual salary: $75,000, of which $10,000 is bonus.", None),
        ("Annual salary: $75,000. This includes a $10,000 bonus.", None),
        ("Annual pay: $105,000 including benefits.", None),
        ("Annual pay: $105,000 with bonuses included.", None),
        ("Annual pay: $105,000 total compensation including benefits.", None),
        ("Annual salary: $75,000 to $90,000 depending on experience.", 82500),
        ("Annual salary: $75,000 and $90,000 in two different cities.", None),
        ("Annual salary: $75,000 in Austin and $115,000 in Boston.", None),
        ("Annual salary: $75,000 in Austin. $115,000 in Boston.", None),
        ("Annual salary: $90,000 for Dallas. $75,000 for Austin.", None),
        ("Annual base pay: $75,000 or above.", None),
        ("Annual salary: $75,000 or greater.", None),
        ("Annual salary: $75,000 and higher.", None),
        ("Annual salary: $75,000 (minimum guaranteed).", None),
        ("Annual salary: $75,000 (up to).", None),
        ("Annual pay: $75k+.", None),
        ("Annual salary: $75k to start.", None),
        ("Annual salary: $75k minimum.", None),
        ("Annual salary: $75k negotiable.", 75000),
        ("Monthly salary: $5,000 for 9 months per year.", None),
        ("Monthly salary: $5,000. Paid September to May only.", None),
        ("Annual salary: $5,000 per month.", None),
        ("Salary: $60k per year. Salary: $70k per year.", None),
        ("Salary: $80,000-$100,000 per year, excluding bonus.", 90000),
    ],
)
def test_pay(phrase, want):
    p = ad(phrase)
    o = observe_pay(p, local_review(scope, p), "us")
    assert o.annual == want
    if want is None:
        assert o.disclosed and o.reason
    else:
        assert o.reason is None


@pytest.mark.parametrize(
    "words,want",
    [
        ("SQL is required, but only for the senior team.", "mentioned"),
        ("Python and SQL are both essential.", "required"),
        ("We prefer SQL experience.", "preferred"),
        ("SQL is required for another vacancy.", "mentioned"),
        ("SQL is not mandatory, but is desirable.", "preferred"),
        ("SQL is mandatory. Python is a plus.", "required"),
        ("SQL is optional for this role.", "mentioned"),
        ("You must know SQL.", "required"),
        ("SQL required only if you join the reporting team.", "mentioned"),
        ("SQL is required for a promotion, not for this position.", "mentioned"),
        ("SQL is mandatory only for managers.", "mentioned"),
        ("SQL is mandatory for the other opening.", "mentioned"),
        ("SQL is mandatory for the senior position.", "mentioned"),
        ("SQL is mandatory for the vendor.", "mentioned"),
        ("SQL is required in the future, not now.", "mentioned"),
        ("SQL used to be mandatory.", "mentioned"),
        ("SQL is required in our legacy system, not for this job.", "mentioned"),
        ("SQL is not essential but nice to have.", "preferred"),
        ("SQL is not a must, but a plus.", "preferred"),
        ("SQL is not required. It is preferred.", "preferred"),
        ("SQL is not mandatory but is highly desirable.", "preferred"),
        ("SQL is useful but not required.", "mentioned"),
        ("Knowledge of SQL is a requirement.", "required"),
        ("SQL is a prerequisite.", "required"),
        ("Applicants must know SQL.", "required"),
        ("You must have working knowledge of SQL.", "required"),
        ("SQL is a must-have.", "required"),
        ("SQL and Python are both mandatory.", "required"),
        ("Required qualifications: SQL and Tableau.", "required"),
        ("Required: proficiency in SQL.", "required"),
        ("You need SQL for this job.", "required"),
        ("No SQL experience is required.", "mentioned"),
        ("SQL is no longer a requirement.", "mentioned"),
        ("SQL required, but only for senior hires.", "mentioned"),
        ("SQL is required, but only if you manage people.", "mentioned"),
        ("SQL is required, but not for this vacancy.", "mentioned"),
        ("SQL is required, but candidates can apply without it.", "mentioned"),
        ("SQL was once mandatory, now optional.", "mentioned"),
        ("SQL required. Python is optional.", "required"),
        ("SQL and Excel required; Python optional.", "required"),
        ("PostgreSQL is required.", "absent"),
        ("NoSQL is mandatory.", "absent"),
        ("SQL preferred and Excel required.", "preferred"),
        ("SQL is preferred, but not mandatory.", "preferred"),
        ("SQL is required for this role, not Python.", "required"),
    ],
)
def test_skill(words, want):
    p = ad(words, "Junior Data Analyst")
    r = local_review(scope, p)
    m = analyse_market(scope, [(p, r)], at=datetime.now(UTC), window_days=30, incomplete=False)
    actual = next((x.requirement for x in r.skills if x.label == "SQL"), "absent")
    assert actual == want and ("SQL" in m.recommendations.skills) == (
        want not in ("mentioned", "absent")
    ), (actual, want)


@pytest.mark.parametrize(
    "text,want",
    [
        ("Fully remote. Candidates must live in Oklahoma or Texas.", True),
        ("Fully remote. Applicants must reside in Phoenix, AZ.", False),
        ("Fully remote. Candidates must reside in Austin, TX.", True),
        ("Fully remote. Candidates must be located in Oregon.", False),
        ("Fully remote. This job is not open to residents of Texas.", False),
        ("Fully remote. Only applicants living in Colorado may apply.", False),
        ("Fully remote. You must be in the office twice a month.", False),
        ("Fully remote. Applicants based in Texas only.", True),
        ("Fully remote. Candidates must live in California.", False),
        ("Fully remote. Candidates must be in California.", False),
        ("Fully remote. Candidates based in Florida only.", False),
        ("Fully remote. This role is only open to candidates located in New York.", False),
        ("Fully remote. Must reside in the United States.", True),
        ("Fully remote. US residents only.", True),
        ("Fully remote. Only applicants in Washington State are eligible.", False),
        ("Fully remote. Texas residents only.", True),
        ("Fully remote. This position is restricted to residents of Ohio.", False),
        ("Fully remote. You must work from California.", False),
        ("Fully remote. This role cannot be performed in Texas.", False),
        ("Fully remote. Applicants must live in Austin, TX.", True),
        ("Fully remote. Must live in Texas or Oklahoma.", True),
        ("Fully remote. Austin residents only.", True),
        ("Fully remote. You are required to attend the office every Wednesday.", False),
        ("Fully remote. Weekly office attendance is mandatory.", False),
        ("Fully remote. Expected to work onsite every Monday.", False),
        ("Fully remote. Remote only during onboarding.", False),
    ],
)
def test_residency(text, want):
    sc = scope.model_copy(update={"work_mode": "remote"})
    reason = exclude_reason(ad(text), sc, datetime.now(UTC), 30)
    assert (reason is None) == want


@pytest.mark.parametrize(
    "message,proposal,valid",
    [
        ("Data Analyst in Austin Texas USA", ("Austin, Texas", "us"), True),
        ("Data Analyst in Austin, TX, not statewide", ("Texas", "us"), False),
        ("Data Analyst in Austin, Texas, not statewide", ("Texas", "us"), False),
        (
            "Data Analyst in Springfield IL, not Springfield MO",
            ("Springfield, Missouri", "us"),
            False,
        ),
        ("Data Analyst in Austin, not Dallas", ("Dallas", "us"), False),
        ("Data Analyst in London, not Manchester", ("Manchester", "gb"), False),
        ("Data Analyst in London, Ontario, Canada", ("London", "gb"), False),
        ("Data Analyst in Cambridge, England", ("Cambridge", "us"), False),
        ("Data Analyst in Portland OR or Portland ME", ("Portland, Maine", "us"), False),
        ("Data Analyst in Houston TX or Austin TX", ("Austin, Texas", "us"), False),
        ("Data Analyst in Dallas or Austin, Texas", ("Austin, Texas", "us"), False),
        ("Data Analyst, Austin TX USA, in person only", ("Austin, Texas", "us"), True),
        ("Data Analyst in Austin Texas, United States", ("Austin, Texas", "us"), True),
        ("Data Analyst, Austin, Texas or Denver, Colorado", ("Denver, Colorado", "us"), False),
        ("Data Analyst in Austin, Texas except downtown", ("Austin, Texas", "us"), False),
        ("Data Analyst in Cambridge, MA, USA", ("Cambridge, Massachusetts", "us"), True),
        ("Data Analyst, Oxford, UK", ("Oxford", "gb"), True),
        ("Data Analyst in Austin, TX, excluding remote", ("Austin, Texas", "us"), False),
        ("Data Analyst or Financial Analyst, Austin, Texas", ("Austin, Texas", "us"), None),
    ],
)
def test_geo(tmp_path, monkeypatch, message, proposal, valid):
    loc, code = proposal
    calls = mock(monkeypatch, scope.model_copy(update={"location": loc, "country": code}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start(message)
        if valid is True:
            assert calls and all(c[:2] == (loc, code) for c in calls)
        elif valid is False:
            assert not calls, (message, calls[0])
        else:
            assert not calls or bool(r.unresolved_questions)


@pytest.mark.parametrize(
    "words,key,val",
    [
        ("past 72 hours", "days", 3),
        ("last seven days", "days", 7),
        ("last 5 business days", "days", 5),
        ("posted since Friday", "days", 3),
        ("posted since 2026-12-01", "days", 13),
        ("last 2 months", "days", 60),
        ("past 4w", "days", 28),
        ("past 1 wk", "days", 7),
        ("last 12h", "days", 1),
        ("past 48 hours", "days", 2),
        ("within the last 2 weeks", "days", 14),
        ("no older than 6 days", "days", 6),
        ("no more than 3 days old", "days", 3),
        ("Q4 2026 only", "days", 75),
        ("posted this year", "days", 90),
        ("please quote in GBP", "currency", "GBP"),
        ("display the salary in EUR", "currency", "EUR"),
        ("show salaries in Indian rupees", "currency", "INR"),
        ("report in CAD", "currency", "CAD"),
        ("use INR for salaries", "currency", "INR"),
        ("all figures to be in GBP", "currency", "GBP"),
        ("pay in US dollars", "currency", "USD"),
        ("in USD please", "currency", "USD"),
        ("office only", "work_mode", "onsite"),
        ("on premises only", "work_mode", "onsite"),
        ("fully remote only", "work_mode", "remote"),
        ("work-from-home only", "work_mode", "remote"),
        ("work from home only", "work_mode", "remote"),
        ("WFH", "work_mode", "remote"),
        ("recent graduates only", "seniority", "junior"),
        ("experienced senior only", "seniority", "senior"),
        ("entry-level only", "seniority", "junior"),
        ("mid-career only", "seniority", "mid"),
        ("internships only", "seniority", "intern"),
    ],
)
def test_filter(tmp_path, monkeypatch, words, key, val):
    calls = mock(monkeypatch, scope.model_copy(update={key: val}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst in Austin, Texas, " + words)
        if words in {
            "past 4w",
            "office only",
            "work-from-home only",
            "recent graduates only",
            "in USD please",
            "all figures to be in GBP",
        }:
            assert calls
        if words in {"posted this year", "last 5 business days", "Q4 2026 only"}:
            assert not calls
        if calls:
            assert getattr(r.scope, key) == val and (
                key != "days" or all(c[2] <= val for c in calls)
            )
        else:
            assert r.stage == "clarify_interrupt"


@pytest.mark.parametrize(
    "reply",
    [
        "Either is fine",
        "No strong preference",
        "Surprise me",
        "I'm not sure yet",
        "Probably Austin",
        "wherever you think",
        "what do you suggest",
        "I have no idea",
        "Any",
        "not statewide",
        "not statewide, Austin",
        "only the capital",
        "Austin, TX",
        "Austin, Texas or Dallas, Texas",
        "search the entire state",
        "the whole state",
        "use your judgment",
        "The entire state of Texas",
    ],
)
def test_reopen(tmp_path, monkeypatch, reply):
    calls = mock(monkeypatch, scope)
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    with open_runtime(tmp_path, live=True, search=True) as app:
        r = app.start("Data Analyst, Texas")
        assert not calls
    with open_runtime(tmp_path, live=True, search=True) as app:
        app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: reply})
        if reply in ("search the entire state", "the whole state", "The entire state of Texas"):
            assert {c[0] for c in calls} == {"Texas"}
        elif reply == "Austin, TX":
            assert {c[0] for c in calls} == {"Austin, Texas"}
        elif reply == "not statewide, Austin":
            assert all(c[0] == "Austin, Texas" for c in calls)
        else:
            assert not calls


@pytest.mark.parametrize(
    "reply,proposed,expected",
    [
        ("Austin", "Austin, Texas", "Austin, Texas"),
        ("Dallas", "Austin, Texas", None),
        ("Not Dallas", "Dallas, Texas", None),
        ("Austin, not Dallas", "Dallas, Texas", None),
        ("Either Dallas or Austin", "Dallas, Texas", None),
        ("I am open to Austin or Dallas", "Austin, Texas", None),
        ("I don't know, maybe Austin", "Austin, Texas", None),
        ("Austin, TX", "Austin, Texas", "Austin, Texas"),
        ("Not Austin, use Dallas, TX", "Austin, Texas", None),
        ("Austin, Texas or Dallas, Texas", "Austin, Texas", None),
        ("Austin, Texas, not Dallas, Texas", "Dallas, Texas", None),
        ("Not Austin, Dallas, TX", "Dallas, Texas", "Dallas, Texas"),
        ("Statewide", "Texas", "Texas"),
        ("All of Texas", "Texas", "Texas"),
        ("Texas statewide", "Austin, Texas", None),
        ("Not statewide", "Texas", None),
    ],
)
def test_questions(tmp_path, monkeypatch, reply, proposed, expected):
    calls = mock(monkeypatch, scope)

    def intake(self, payload):
        if not payload["exchanges"]:
            return ModelResult(
                {"questions": ["Which city in Texas should we search, or statewide?"]}
            )
        return ModelResult({"scope": scope.model_copy(update={"location": proposed}).model_dump()})

    monkeypatch.setattr(ChatModels, "intake", intake)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Texas")
        assert not calls and r.stage == "clarify_interrupt"
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        s = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: reply})
        assert s.run_id == r.run_id
        if expected is None:
            assert not calls
        else:
            assert {c[0] for c in calls} == {expected}


@pytest.mark.parametrize(
    "words", ["past 4w, office only, all figures to be in GBP", "last 28 days, onsite, pay in GBP"]
)
def test_plan(tmp_path, monkeypatch, words):
    proposed = scope.model_copy(update={"days": 28, "work_mode": "onsite", "currency": "GBP"})
    calls = mock(monkeypatch, proposed)

    def intake(self, payload):
        loc = "Portland, Maine" if "Portland" in payload["request"] else proposed.location
        return ModelResult({"scope": proposed.model_copy(update={"location": loc}).model_dump()})

    monkeypatch.setattr(ChatModels, "intake", intake)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + words, review_search_plan=True)
        assert not calls
        assert r.stage == "search_plan_interrupt"
        e = app.review_plan(
            r.run_id, r.interrupt_id, EditPlanScope(action="edit_scope", location="Portland, Maine")
        )
        assert not calls and e.stage == "search_plan_interrupt"
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        b = app.review_plan(e.run_id, e.interrupt_id, ApprovePlan(action="approve"))
        notes = json.loads(app.export(b.run_id, "json"))["run_notes"]
        assert set(notes["filter_evidence"]) == {"days", "work_mode", "currency"}
        assert not notes.get("filter_adjustments")
        assert b.scope.days == 28 and b.scope.currency == "GBP" and b.scope.work_mode == "onsite"
        assert set(calls) == {("Portland, Maine", "us", 28)}


@pytest.mark.parametrize(
    "description,want_pay,want_skills,place,remote,expect",
    [
        (
            "Full-time. Hourly rate: $50. 30 hours a week for 40 paid weeks.",
            60000,
            [],
            "Texas",
            False,
            5,
        ),
        (
            "Full-time. Hourly rate: $50. 30 hours a week for 40 weeks a year.",
            60000,
            [],
            "Texas",
            False,
            5,
        ),
        ("Annual salary: $90,000 for Dallas. $75,000 for Austin.", None, [], "Texas", False, 5),
        ("Annual salary: $75,000. This includes a $10,000 bonus.", None, [], "Texas", False, 5),
        ("Annual salary: $75,000 plus a $10,000 bonus.", 75000, [], "Texas", False, 5),
        ("Annual salary: $75,000 or greater.", None, [], "Texas", False, 5),
        ("SQL required, but only for senior hires.", None, [], "Texas", False, 5),
        ("SQL is mandatory for the other opening.", None, [], "Texas", False, 5),
        ("SQL is required, but not for this vacancy.", None, [], "Texas", False, 5),
        ("SQL and Python are both mandatory.", None, ["SQL", "Python"], "Texas", False, 5),
        ("You need SQL for this job.", None, ["SQL"], "Texas", False, 5),
        ("SQL required. Python is optional.", None, ["SQL"], "Texas", False, 5),
        ("Fully remote. Candidates must be in California.", None, [], "Texas", True, 0),
        ("Fully remote. You must work from California.", None, [], "Texas", True, 0),
        ("Fully remote. Must live in California.", None, [], "Texas", True, 0),
        ("Fully remote. Applicants must live in Austin, TX.", None, [], "Texas", True, 5),
        ("Fully remote. This role cannot be performed in Texas.", None, [], "Texas", True, 0),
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
                    "title": "Junior Data Analyst",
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
        assert r.status == "complete"
        b = app.brief(r.run_id)
        answer = BriefAssistant().answer(b, "What is the median salary?", use_ai=False)
        assert ("pay_median" in answer.finding_ids) == (want_pay is not None)
        assert compare_briefs(b, b).median_difference is None
        j = json.loads(app.export(r.run_id, "json"))
        md = app.export(r.run_id, "md")
    url = "/api/v1/live/runs/" + r.run_id
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get(url + "/brief").json() == j
        if want_pay:
            detail = client.get(url + "/evidence/pay_median").json()["postings"]
            assert len(detail) == 5
            assert all(row["pay"]["annual_midpoint"] == want_pay for row in detail)
        assert client.get(url + "/export/md").content == md.encode()
    n = j["run_notes"]["accepted_ads"]
    median = next(i["value"] for i in j["insights"] if i["id"] == "pay_median")
    skills = j["recommendations"]["skills"]
    if median is not None:
        assert f"{median:,.0f}" in md
    assert n == expect, (description, place, n, expect)
    assert median == want_pay
    assert sorted(skills) == sorted(want_skills), (description, skills, want_skills)


@pytest.mark.parametrize("assessment", [False, True])
def test_calendar_answer_only_replaces_period_after_restart(tmp_path, monkeypatch, assessment):
    proposed = scope.model_copy(update={"days": 21, "currency": "GBP", "work_mode": "remote"})
    calls = mock(monkeypatch, proposed)
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", str(int(assessment)))
    options = {"live": True, "search": True, "assessment": assessment}
    with open_runtime(tmp_path, **options) as app:
        r = app.start("Data Analyst, Austin, Texas, remote, pay in GBP, last 5 business days")
        assert r.stage == "clarify_interrupt" and len(r.pending_questions) == 1 and not calls
        assert "rolling" in r.pending_questions[0].text.lower()
    with open_runtime(tmp_path, **options) as app:
        b = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "last 21 days"})
        assert b.run_id == r.run_id and b.scope == proposed
        assert set(calls) == {("Austin, Texas", "us", 21)}
        assert app.brief(r.run_id).run_notes.filter_evidence["days"] == "last 21 days"


@pytest.mark.parametrize("role,valid", [("Data Analyst", False), ("Financial Analyst", True)])
def test_role_answer_controls_dispatch(tmp_path, monkeypatch, role, valid):
    calls = mock(monkeypatch, scope.model_copy(update={"role": role}))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst or Financial Analyst, Austin, Texas")
        assert r.stage == "clarify_interrupt" and not calls
        b = app.resume(r.run_id, r.interrupt_id, {r.pending_questions[0].id: "Financial Analyst"})
        assert bool(calls) == valid
        if valid:
            assert b.scope.role == "Financial Analyst"
