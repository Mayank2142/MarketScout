"""Adversarial wording, matched controls and end-to-end cohort checks."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.api import create_app
from scout.brief_questions import BriefAssistant
from scout.compare import compare_briefs
from scout.config import Limits
from scout.contracts import ApprovePlan, HiringRequest, Posting, ProviderPage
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
    "phrase,amount",
    [
        ("Annual salary: $95,000 for Austin.", 95000),
        ("Annual salary: $95,000 for San Diego only.", None),
        ("Annual salary: $95,000 (Dallas only).", None),
        ("Annual salary: $95,000 in Austin, Minnesota.", None),
        ("Annual salary: $95,000 in Austin, Texas.", 95000),
        ("Annual salary: $95,000 in Texas.", 95000),
        ("Annual salary: $95,000 in Austin or $85,000 in Plano.", None),
        ("Annual salary: $95,000 for Austin. Boston pays $110,000.", None),
        ("Annual salary: $95,000, with a $5,000 bonus included.", None),
        ("Annual salary: $95,000 plus a $5,000 bonus.", 95000),
        ("Annual salary: $95,000, including $15,000 variable pay.", None),
        ("Annual salary: $95,000, of which 20% is performance pay.", None),
        ("Annual base salary: $90,000. Total compensation: $120,000.", 90000),
        ("Annual salary: $95,000 or less.", None),
        ("Annual salary: $95,000 upwards.", None),
        ("Annual salary: $95,000 to $125,000.", 110000),
        ("Annual salary: $95,000 to $125,000 plus bonus.", 110000),
        ("Full time. Hourly rate: $42. 36 hours/week, forty-five paid weeks.", 68040),
        ("Full time. Hourly rate: $42. 36 hours/week, 45 paid weeks.", 68040),
        ("Full time. Hourly rate: $42. 36 hours/week, paid for 45 weeks.", 68040),
        ("Full time. Hourly rate: $42. 36 hours/week, paid for only 45 weeks.", 68040),
        # "Off" does not establish unpaid leave.
        ("Full time. Hourly rate: $42. 36 hours/week, 45 weeks on and 7 weeks off.", None),
        ("Full time. Hourly rate: $42. 36 hours/week, 45 paid weeks a year.", 68040),
        ("Full time. Hourly rate: $42. 36 hours/week. Paid only during school terms.", None),
        ("Full time. Hourly rate: $42. 36 hours/week, 6 months each year.", None),
        ("Full time. Hourly rate: $42. 36 hours/week, fixed term of 120 days.", None),
        ("Monthly salary: $4,000. Paid for eight months each year.", 32000),
        ("Monthly salary: $4,000 paid for 6 months per year.", 24000),
        ("Monthly salary: $4,000. Paid for the first half of each year.", 24000),
        ("Monthly salary: $4,000. Paid for half the year.", 24000),
        ("Monthly salary: $4,000. Paid for 12 months a year.", 48000),
        ("Base salary: $120k per year.", 120000),
        ("Salary: $120,000 per year.", 120000),
        ("Base salary: USD 110,000–130,000 per year.", 120000),
        ("Annual salary: $105,000 (Austin only).", 105000),
        ("Annual salary: $105,000 (Austin, MN only).", None),
        ("Annual salary: $105,000 in Austin TX.", 105000),
        ("Annual salary: $105,000 for Austin MN.", None),
        ("Annual pay: $105,000 (Dallas, TX).", None),
        ("Annual pay: $105,000 for Austin, TX, including relocation.", None),
        ("Annual salary: $105,000. Includes a discretionary bonus.", None),
        ("Annual salary: $105,000. Bonus is paid separately.", 105000),
        ("Annual salary: $105,000 with a 10% annual bonus included.", None),
        ("Annual salary: $105,000 to $115,000, plus a hiring bonus.", 110000),
        ("Annual pay: $100k. Total compensation: $115k.", 100000),
        ("Monthly salary: $3500. Paid for the second half of each year.", 21000),
        ("Monthly salary: $3500. Paid only for the last half of the year.", 21000),
        ("Hourly rate: $40. 30 hours per week. Paid for only 42 weeks.", None),
        ("Full time. Hourly rate: $40. 30 hours per week. Paid for only 42 weeks.", 50400),
        ("Hourly pay: $40. 30 hours per week. Paid during academic terms.", None),
        ("Full time. $35/hour. 30 hours per week. School term only.", None),
        ("Full time. $35/hour. 30 hours per week. Paid only when school is in session.", None),
        ("Annual pay: $105,000 (minimum).", None),
    ],
)
def test_pay(phrase, amount):
    p = ad(phrase)
    o = observe_pay(p, local_review(scope, p), "us", location=scope.location)
    assert o.annual == amount


@pytest.mark.parametrize(
    "phrase,amount",
    [
        ("Salary: 15 LPA.", 1500000),
        ("Salary: 10-14 LPA.", 1200000),
        ("Salary: 10–14 LPA.", 1200000),
        ("Salary: 10 to 14 lakhs per annum.", 1200000),
        ("Annual salary: Rs 12 lakh.", 1200000),
        ("Annual salary: ₹12,00,000.", 1200000),
        ("Monthly salary: Rs. 60,000.", 720000),
        ("Monthly salary: ₹60,000.", 720000),
        ("Salary: ₹1,00,000 per month.", 1200000),
        ("Salary: ₹12 lakh p.a.", 1200000),
        ("Salary: INR 12 LPA (CTC).", None),
        ("Salary: INR 12 LPA CTC.", None),
        ("Base salary: 12 LPA. CTC: 15 LPA.", 1200000),
        ("Salary: 12 LPA, comprising 10 LPA fixed and 2 LPA variable.", None),
        ("Annual salary: 15 lakhs for Mumbai.", None),
        ("Salary: 18 LPA (cost to company).", None),
        ("Salary: INR 10-16 LPA (CTC).", None),
        ("Base pay: 14 LPA. CTC: 18 LPA.", 1400000),
        ("Salary: INR 16 lakh p.a.", 1600000),
        ("Salary: 14 LPA for Bangalore only.", 1400000),
        ("Salary: 14 LPA (Chennai only).", None),
    ],
)
def test_in(phrase, amount):
    s = HiringRequest(role="Data Analyst", location="Bengaluru", country="in")
    p = ad(phrase).model_copy(update={"locations": ["Bengaluru, Karnataka"]})
    o = observe_pay(p, local_review(s, p), "in", location=s.location)
    assert o.annual == amount


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("SQL and Python are essential.", "required"),
        ("Experience with SQL is required.", "required"),
        ("SQL is required only for senior positions.", "mentioned"),
        ("SQL is required. Junior applicants are exempt.", "mentioned"),
        ("SQL is compulsory for managers only.", "mentioned"),
        ("SQL is mandatory, except for junior applicants.", "mentioned"),
        ("SQL is required for this vacancy.", "required"),
        ("SQL is optional but preferred.", "preferred"),
        ("Experience in SQL would be a plus.", "preferred"),
        ("SQL is useful. It is not required.", "mentioned"),
        ("SQL isn't required.", "mentioned"),
        ("You don't need SQL.", "mentioned"),
        ("SQL experience is desirable but not essential.", "preferred"),
        ("Knowledge of SQL is mandatory.", "required"),
        ("You must have experience with SQL or Python.", "mentioned"),
        ("SQL or Python is required, either one is sufficient.", "mentioned"),
        ("We require SQL proficiency.", "required"),
        ("SQL was mandatory in the previous role.", "mentioned"),
        ("Our partner requires SQL, not us.", "mentioned"),
        ("SQL used to be required but is optional now.", "mentioned"),
        ("No experience with SQL is needed.", "mentioned"),
        ("SQL is required for this role. Python is not required.", "required"),
        ("You must be comfortable using SQL.", "required"),
        ("Preferred qualifications include SQL and Tableau.", "preferred"),
        ("SQL is required after promotion.", "mentioned"),
        ("You will need SQL after promotion.", "mentioned"),
    ],
)
def test_skill(phrase, expected):
    p = ad(phrase, "Junior Data Analyst")
    v = next((s.requirement for s in local_review(scope, p).skills if s.label == "SQL"), "absent")
    assert v == expected


@pytest.mark.parametrize(
    "text,ok",
    [
        ("Must reside in Austin, TX.", True),
        ("Residents of Texas only.", True),
        ("Must live in Austin, Minnesota.", False),
        ("US only, excluding TX.", False),
        ("Open nationwide except for residents of Texas.", False),
        ("Applicants must live in Texas, Oklahoma or Arkansas.", True),
        ("Candidates must live in California or Oregon.", False),
        ("Candidates must be based in CA, OR or WA.", False),
        ("Candidates must be based in TX, OK or AR.", True),
        ("Not available to applicants in Texas.", False),
        ("This role is not available in Texas.", False),
        ("Applicants must work from the state of California.", False),
        ("Applicants must reside in the state of Texas.", True),
        ("Texas-based applicants cannot apply.", False),
        ("We are unable to hire in Texas.", False),
        ("Candidates must reside in Texas to be considered.", True),
        ("Only residents of the United States may apply.", True),
        ("Applicants are required to work from the Dallas office on Fridays.", False),
        ("Three days per month in the office are required.", False),
        ("Work from home with no office attendance required.", True),
        ("Quarterly meetings in the office are optional.", True),
        ("Texas applicants are welcome.", True),
        ("Applicants may not be based in Texas.", False),
        ("We cannot hire applicants in TX.", False),
        ("Not open to candidates from Texas.", False),
        ("Not open to candidates from Nevada.", True),
        ("Only residents of Texas or New Mexico may apply.", True),
        ("Applicants must be based in the state of TX.", True),
        ("Open in all states except for residents of TX.", False),
        ("Open to residents of all states except Texas.", False),
        ("Residents of Texas are excluded.", False),
        ("Candidates in Texas are not eligible.", False),
        ("No office attendance is required.", True),
        ("One day a month in the office is mandatory.", False),
        ("One day a month in the office is optional.", True),
        ("Four days per quarter onsite are required.", False),
        ("Monthly office attendance is mandatory.", False),
        ("Candidates must be based in Austin, MN or Dallas, TX.", False),
        ("Applicants must reside in CA, TX, or NM.", True),
    ],
)
def test_remote(text, ok):
    r = exclude_reason(
        ad("Fully remote. " + text),
        scope.model_copy(update={"work_mode": "remote"}),
        datetime.now(UTC),
        30,
    )
    assert (r is None) == ok


@pytest.mark.parametrize(
    "reply,target",
    [
        ("Austin please", "Austin, Texas"),
        ("Dallas please", "Dallas, Texas"),
        ("Entire state", "Texas"),
        ("Austin, TX. Change to Plano, TX", "Plano, Texas"),
        ("Houston, TX please", "Houston, Texas"),
        ("Austin and Houston", None),
        ("Dallas, TX or Austin, TX", None),
        ("just pick a city", None),
        ("any big Texas city", None),
        ("some big city in Texas", None),
        ("please decide for me", None),
        ("near the state capital", None),
        ("state capital", None),
        ("largest city", None),
        ("outside Austin", None),
        ("Austin, I'm not sure", None),
        ("The city of Austin", "Austin, Texas"),
        ("no particular city", None),
        ("anywhere in Texas except Houston", None),
        ("No thanks", None),
    ],
)
def test_local_reply(tmp_path, monkeypatch, reply, target):
    calls = mock(monkeypatch, scope)
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    with open_runtime(tmp_path, live=True, search=True) as a:
        r = a.start("Data Analyst, Texas")
        assert r.stage == "clarify_interrupt" and not calls
    with open_runtime(tmp_path, live=True, search=True) as a:
        v = a.resume(r.run_id, r.interrupt_id, {q.id: reply for q in r.pending_questions})
        assert v.run_id == r.run_id
        assert not calls or {q[0] for q in calls} == {target}


@pytest.mark.parametrize(
    "reply,city,allow",
    [
        ("Austin, TX", "Austin", True),
        ("Austin, TX. Change to Plano, TX", "Austin", False),
        ("Austin, TX. Change to Plano, TX", "Plano", True),
        ("Austin, TX. No, Dallas, TX", "Austin", False),
        ("Austin, TX. Make that Dallas, TX.", "Austin", False),
        ("Dallas, TX instead of Austin, TX", "Austin", False),
        ("Austin, TX and Dallas, TX", "Austin", False),
        ("Austin, TX / Dallas, TX", "Dallas", False),
        ("Austin, TX or San Antonio, TX", "Austin", False),
        ("Neither Dallas, TX nor Austin, TX", "Austin", False),
        ("Austin, TX; exclude Dallas, TX", "Dallas", False),
        ("Dallas, TX. Actually Austin, TX.", "Austin", True),
        ("Dallas, TX. Actually Austin, TX.", "Dallas", False),
        ("Austin, Texas. Correction: Plano, TX", "Plano", True),
        ("Austin, Texas. Correction: Plano, TX", "Austin", False),
    ],
)
def test_resume_with_model(tmp_path, monkeypatch, reply, city, allow):
    proposed = scope.model_copy(update={"location": city + ", Texas"})
    calls = mock(monkeypatch, proposed)

    def intake(self, payload):
        if not payload["exchanges"]:
            return ModelResult({"questions": ["Which city in Texas should I use?"]})
        return ModelResult({"scope": proposed.model_dump()})

    monkeypatch.setattr(ChatModels, "intake", intake)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Texas")
        assert r.stage == "clarify_interrupt" and not calls
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        v = app.resume(r.run_id, r.interrupt_id, {q.id: reply for q in r.pending_questions})
        assert v.run_id == r.run_id
        assert bool(calls) == allow


@pytest.mark.parametrize(
    "words,field,value",
    [
        ("last 10 days", "days", 10),
        ("last 2 weeks", "days", 14),
        ("previous 14 days", "days", 14),
        ("posted within the past 48 hours", "days", 2),
        ("10-day-old postings or newer", "days", 10),
        ("5-day working week", "days", None),
        ("2 days onsite weekly", "days", None),
        ("must join in 5 days", "days", None),
        ("four weeks paid vacation", "days", None),
        ("30 days' notice", "days", None),
        ("two days of remote work weekly", "days", None),
        ("5 days PTO", "days", None),
        ("4 weeks of annual leave", "days", None),
        ("posted in last twenty-eight days", "days", 28),
        ("two-month contract", "days", None),
        ("salary in GBP", "currency", "GBP"),
        ("GBP salaries", "currency", "GBP"),
        ("in Canadian dollars", "currency", "CAD"),
        ("quote pay as USD", "currency", "USD"),
        ("INR-denominated pay", "currency", "INR"),
        ("currency: EUR", "currency", "EUR"),
        ("on-site only", "work_mode", "onsite"),
        ("WFH only", "work_mode", "remote"),
        ("home-based only", "work_mode", "remote"),
        ("entry-level only", "seniority", "junior"),
        ("junior roles only", "seniority", "junior"),
        ("senior positions only", "seniority", "senior"),
    ],
)
def test_interpret(tmp_path, monkeypatch, words, field, value):
    proposed = scope.model_copy(update={field: value})
    calls = mock(monkeypatch, proposed)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + words, review_search_plan=True)
        assert not calls
        if r.stage == "clarify_interrupt":
            return
        assert r.stage == "search_plan_interrupt"
        assert getattr(r.scope, field) == value


@pytest.mark.parametrize(
    "suffix,mode",
    [
        ("5 days PTO", "age"),
        ("four weeks paid vacation", "age"),
        ("last 5 days", "5"),
        ("posted in the last 28 days", "28"),
        ("home-based only", "remote"),
        ("GBP salaries", "GBP"),
        ("salary in GBP", "GBP"),
        ("INR-denominated pay", "INR"),
        ("last 14 days, two days of remote work weekly", "14"),
    ],
)
def test_executed(tmp_path, monkeypatch, suffix, mode):
    fields = (
        {}
        if mode == "age"
        else {"days": int(mode)}
        if mode.isdigit()
        else {"work_mode": "remote"}
        if mode == "remote"
        else {"currency": mode}
    )
    calls = mock(monkeypatch, scope.model_copy(update=fields))
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + suffix)
        if not calls:
            assert r.stage == "clarify_interrupt"
            return
        assert r.scope == scope.model_copy(update=fields)
        if mode.isdigit():
            assert {c[2] for c in calls} == {int(mode)}


@pytest.mark.parametrize(
    "tail,expected,market",
    [
        ("Annual salary: $110,000.", 6, "Austin"),
        ("Annual salary: $110,000 (Dallas only).", 5, "Austin"),
        ("Annual salary: $110,000 in Austin, Minnesota.", 5, "Austin"),
        ("Annual salary: $110,000 for Houston.", 5, "Austin"),
        ("Annual salary: $110,000 including benefits.", 5, "Austin"),
        ("Annual salary: $110,000, with a $20,000 bonus included.", 5, "Austin"),
        ("Salary: INR 11 LPA (CTC).", 5, "Bengaluru"),
        ("Salary: INR 11 LPA.", 6, "Bengaluru"),
    ],
)
def test_mixed(tmp_path, monkeypatch, tail, expected, market):
    india = market == "Bengaluru"
    region = ["India", "Karnataka", market] if india else ["United States", "Texas", market]
    loc = market if india else "Austin, Texas"
    country = "in" if india else "us"
    calls = mock(
        monkeypatch, scope.model_copy(update={"location": loc, "country": country, "days": 14})
    )

    def review(self, payload):
        return ModelResult(
            {
                "records": [
                    {
                        "posting_id": p["posting_id"],
                        "relevant": True,
                        "pay_quote": None,
                        "skills": [],
                    }
                    for p in payload["postings"]
                ]
            }
        )

    monkeypatch.setattr(ChatModels, "extract", review)

    def fetch(self, q, page):
        calls.append((q.location, q.days))
        rows = []
        for i in range(9):
            pay = (
                tail
                if i == 5
                else f"Salary: INR {i + 6} LPA."
                if india
                else f"Annual salary: ${60000 + 10000 * i}."
            )
            ident = 0 if i == 7 else i
            rows.append(
                Adzuna._parse(
                    {
                        "id": str(ident),
                        "title": "Data Analyst",
                        "description": pay + " SQL and PostgreSQL required. Postgres required.",
                        "location": {"area": region},
                        "company": {"display_name": "Acme" if i < 2 else "Employer " + str(i)},
                        "created": (
                            datetime.now(UTC) - timedelta(days=[1, 2, 3, 4, 10, 12, 2, 1, 20][i])
                        ).isoformat(),
                        "redirect_url": f"https://www.adzuna.com/details/{1 if i == 6 else ident}?source={i}",
                    },
                    country,
                )
            )
        return ProviderPage(postings=rows, returned_rows=len(rows), exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=6)
    ) as app:
        r = app.start(f"Data Analyst, {loc}, past 14 days", review_search_plan=True)
        assert r.stage == "search_plan_interrupt" and not calls
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=6)
    ) as app:
        v = app.review_plan(r.run_id, r.interrupt_id, ApprovePlan(action="approve"))
        assert r.run_id == v.run_id and set(calls) == {(loc, 14)}
        b = app.brief(r.run_id)
        f = {x.id: x for x in b.insights}
        assert (
            b.run_notes.accepted_ads == 6
            and f["recent_7d"].value == 4
            and f["employer_1"].value == 2
        )
        assert f["skill_1"].value == f["skill_2"].value == 6 and "skill_3" not in f
        assert f["pay_median"].support_count == expected
        unit = 100000 if india else 10000
        assert [f[x].value for x in ["pay_q1", "pay_median", "pay_q3"]] == [
            unit * x for x in ([7, 8, 9] if expected == 5 else [7.25, 8.5, 9.75])
        ]


@pytest.mark.parametrize(
    "description,want_pay,want_skills,place,remote,expect",
    [
        ("Annual salary: $95,000 for San Diego only.", None, [], "Texas", False, 5),
        ("Annual salary: $95,000 (Dallas only).", None, [], "Texas", False, 5),
        ("Annual salary: $95,000 in Austin, Minnesota.", None, [], "Texas", False, 5),
        ("Annual salary: $95,000 in Austin, Texas.", 95000, [], "Texas", False, 5),
        ("Annual salary: $95,000, with a $5,000 bonus included.", None, [], "Texas", False, 5),
        (
            "Full time. Hourly rate: $42. 36 hours/week. Paid only during school terms.",
            None,
            [],
            "Texas",
            False,
            5,
        ),
        (
            "Monthly salary: $4,000. Paid for the first half of each year.",
            24000,
            [],
            "Texas",
            False,
            5,
        ),
        ("Monthly salary: $4,000. Paid for half the year.", 24000, [], "Texas", False, 5),
        ("SQL is required. Junior applicants are exempt.", None, [], "Texas", False, 5),
        ("SQL is optional but preferred.", None, ["SQL"], "Texas", False, 5),
        ("SQL and Python are essential.", None, ["SQL", "Python"], "Texas", False, 5),
        ("SQL is mandatory, except for junior applicants.", None, [], "Texas", False, 5),
        ("Fully remote. Not available to applicants in Texas.", None, [], "Texas", True, 0),
        ("Fully remote. We are unable to hire in Texas.", None, [], "Texas", True, 0),
        ("Fully remote. Applicants must reside in the state of Texas.", None, [], "Texas", True, 5),
        (
            "Fully remote. Three days per month in the office are required.",
            None,
            [],
            "Texas",
            True,
            0,
        ),
        ("Fully remote. This role is not available in Texas.", None, [], "Texas", True, 0),
    ],
)
def test_publish(tmp_path, monkeypatch, description, want_pay, want_skills, place, remote, expect):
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
        observed = next(f.value for f in b.insights if f.id == "pay_median")
        assert ("pay_median" in answer.finding_ids) == (observed is not None)
        assert compare_briefs(b, b).median_difference is None
        j = json.loads(app.export(r.run_id, "json"))
        md = app.export(r.run_id, "md")
    url = "/api/v1/live/runs/" + r.run_id
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get(url + "/brief").json() == j
        if observed:
            detail = client.get(url + "/evidence/pay_median").json()["postings"]
            assert len(detail) == 5
            assert all(row["pay"]["annual_midpoint"] == observed for row in detail)
        assert client.get(url + "/export/md").content == md.encode()
    n = j["run_notes"]["accepted_ads"]
    median = next(i["value"] for i in j["insights"] if i["id"] == "pay_median")
    skills = j["recommendations"]["skills"]
    if median is not None:
        assert f"{median:,.0f}" in md
    assert n == expect, (description, place, n, expect)
    assert median == want_pay
    guidance = j["recommendations"]["salary_note"]
    if want_pay:
        assert "middle half of 5 comparable" in guidance
    elif "bonus included" in description:
        assert "fixed pay separately" in guidance
    elif "Dallas only" in description:
        assert "selected location" in guidance
    elif "school terms" in description:
        assert "working year" in guidance
    assert sorted(skills) == sorted(want_skills), (description, skills, want_skills)


@pytest.mark.parametrize(
    "phrase,expected",
    [
        ("SQL is required. Entry-level candidates are exempt.", {}),
        ("SQL is required. Senior candidates are exempt.", {"SQL": "required"}),
        ("SQL is mandatory except for juniors.", {}),
        ("SQL is mandatory, except for senior applicants.", {"SQL": "required"}),
        ("Python and SQL are mandatory. Junior applicants are exempt.", {}),
        ("SQL is optional, but highly desirable.", {"SQL": "preferred"}),
        ("You must know SQL or Python. Git is required.", {"Git": "required"}),
        ("You must know SQL and Python.", {"Python": "required", "SQL": "required"}),
        ("You must know Python or SQL. Both are acceptable.", {}),
        ("Postgres or PostgreSQL is required.", {"PostgreSQL": "required"}),
        ("Our vendor requires SQL. We require Python.", {"Python": "required"}),
        ("Python is optional but strongly preferred.", {"Python": "preferred"}),
        ("SQL is preferred, not required.", {"SQL": "preferred"}),
        ("SQL is mandatory. Python is optional.", {"SQL": "required"}),
    ],
)
def test_skill_sets(phrase, expected):
    review = local_review(scope, ad(phrase, "Junior Data Analyst"))
    assert {
        s.label: s.requirement for s in review.skills if s.requirement != "mentioned"
    } == expected


@pytest.mark.parametrize(
    "role,title",
    [
        ("TypeScript Engineer", "TypeScript Developer"),
        ("User Experience Researcher", "UX Researcher"),
        ("Product Operations Manager", "Product Ops Manager"),
        ("Goods and Services Tax Consultant", "GST Consultant"),
    ],
)
def test_alias_relevance_in_both_directions(role, title):
    for requested, found in [(role, title), (title, role)]:
        request = scope.model_copy(update={"role": requested})
        assert local_review(request, ad("", found)).relevant
        assert not local_review(request, ad("", "Data Analyst")).relevant


def test_alternatives_keep_posting_evidence_without_mandatory_counts():
    p = ad("We require SQL or Python.")
    market = analyse_market(
        scope, [(p, local_review(scope, p))], at=datetime.now(UTC), window_days=30, incomplete=False
    )
    assert set(market.recommendations.skills) == {"SQL", "Python"}
    choices = [f for f in market.findings if f.id.startswith("requested_skill_")]
    assert len(choices) == 2
    for choice in choices:
        assert choice.posting_ids == [p.posting_id]
        assert "0 required, 0 preferred, 1 as a choice of Python or SQL" in choice.statement
