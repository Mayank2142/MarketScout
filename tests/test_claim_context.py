"""Claim-level qualifiers, scoped choices and publication after approval."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.analysis import ground_review, local_review
from scout.api import create_app
from scout.brief_questions import BriefAssistant
from scout.config import Limits
from scout.contracts import (
    ApprovePlan,
    Extraction,
    HiringRequest,
    Posting,
    ProviderPage,
    SkillMention,
)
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
    "line,want",
    [
        ("Salary: $75,000 per year, plus a separate $10,000 bonus.", 75000),
        ("Annual salary: $80,000 to $100,000.", 90000),
        ("Annual base salary: $90k. Annual bonus: $5,000.", 90000),
        ("Annual salary: $95,000, of which $5,000 is variable.", None),
        ("Annual salary: $95,000, $5,000 of which is a bonus.", None),
        ("Annual salary: $95,000 (base $80,000 plus $15,000 bonus).", None),
        ("Annual salary: $95,000 (includes $5k signing bonus).", None),
        ("Annual pay: $95,000. This figure includes a bonus of $5,000.", None),
        ("Annual pay: $95,000. This includes a bonus of $5,000.", None),
        ("Annual salary: $95,000. Of that, $5,000 is a bonus.", None),
        ("Annual salary: $95,000 including all incentives.", None),
        ("Annual salary: $95,000. Bonus is on top.", 95000),
        ("Annual pay: $95,000 starting rate.", None),
        ("Annual pay: $95,000 or better.", None),
        ("Salary: $95,000+ per year.", None),
        ("Annual salary: $95,000 for Austin, TX only.", 95000),
        ("Annual salary: $95,000 for Austin, MN only.", None),
        ("Annual salary: $95,000 (Dallas, Texas only).", None),
        ("Annual salary: $95,000. This rate applies to Dallas only.", None),
        ("Annual salary: $95,000. Dallas applicants only.", None),
        ("Annual salary: $95,000 in Austin, Canada.", None),
        ("Dallas only: annual salary: $95,000.", None),
        ("For Dallas, annual salary: $95,000.", None),
        ("For Austin, TX: annual salary: $95,000.", 95000),
        ("Full time. Hourly pay: $50. 32 hours per week. 40 paid weeks/year.", 64000),
        ("Full time. Hourly pay: $50. 32 hours per week. 10 unpaid weeks each year.", None),
        ("Full time. Hourly pay: $50. 32 hours per week. Paid from September through April.", None),
        ("Full time. Hourly pay: $50. 32 hours per week. Two semesters only.", None),
        ("Full time. Hourly pay: $50. 32 hours per week. Only paid for 180 days per year.", None),
        ("Full time. Hourly pay: $50. 32 hours per week, paid 10 months a year.", None),
        ("Full-time. Hourly rate: $40. Schedule: 4 days a week, 8 hours a day.", None),
        ("Full time. Monthly salary: $5,000. Paid for only nine months each year.", 45000),
        ("Monthly salary: $5,000 for the first six months. $6,000 monthly thereafter.", None),
        ("Monthly salary: $5,000. Work is year-round.", 60000),
        ("Annual pay: $85,000. After probation the salary is $90,000 per year.", None),
        ("Annual pay: $85,000. After probation it rises to $90,000.", None),
        ("Monthly pay: $6,000. Paid for the first quarter of every year.", 18000),
        ("Monthly pay: $6,000. Paid only during summer.", None),
    ],
)
def test_salary(line, want):
    p = ad(line)
    o = observe_pay(p, local_review(scope, p), "us", location=scope.location)
    assert o.annual == want


@pytest.mark.parametrize(
    "line,want",
    [
        ("Base salary: 9 LPA. CTC: 12 LPA.", 900000),
        ("Salary: 12 LPA (including 2 LPA variable pay).", None),
        ("Salary: INR 12 LPA. Fixed pay is 9 LPA.", None),
        ("Salary: INR 12 LPA of which 2 LPA is variable.", None),
        ("Salary: 12 LPA with 20% variable pay.", None),
        ("Salary: 12 LPA. This is the total CTC.", None),
        ("Annual salary: INR 8,00,000 - 10,00,000.", 900000),
        ("Salary: 12 to 16 LPA.", 1400000),
        ("Salary: INR 1,00,000 per month.", 1200000),
        ("Salary: 12 LPA for Mumbai only.", None),
        ("Annual pay: 12 lakh for Bangalore.", 1200000),
        ("Salary: 12 LPA (Bangalore only).", 1200000),
        ("Annual salary: Rs. 10 lakh plus a performance bonus.", 1000000),
        ("Salary: 15 LPA (12 fixed + 3 variable).", None),
    ],
)
def test_india(line, want):
    sc = scope.model_copy(update={"location": "Bengaluru", "country": "in"})
    p = ad(line).model_copy(update={"locations": ["Bengaluru, Karnataka"]})
    o = observe_pay(p, local_review(sc, p), "in", location=sc.location)
    assert o.annual == want


@pytest.mark.parametrize(
    "line,ok",
    [
        ("US residents only.", True),
        ("Texas residents only.", True),
        ("You must be based in TX or CO.", True),
        ("Must be based in TX, OK, or LA.", True),
        ("Open to residents of Texas and Oklahoma.", True),
        ("We hire in every US state except Texas.", False),
        ("We hire in all states other than Texas.", False),
        ("We cannot hire in Texas or Florida.", False),
        ("This position is unavailable in Texas.", False),
        ("This role is not open to Texas residents.", False),
        ("Texas is excluded.", False),
        ("We are not hiring in Texas.", False),
        ("Only candidates residing in California may apply.", False),
        ("Applicants must be based in Canada.", False),
        ("Applicants must live within 30 miles of Boston.", False),
        ("Occasional office visits are mandatory.", False),
        ("Must be in our office twice a month.", False),
        ("Office visits are entirely optional.", True),
        ("No in-person meetings are required.", True),
        ("Remote until the end of March, then in office.", False),
        ("Required to be onsite once a month.", False),
        ("Work from anywhere in the USA, including Texas.", True),
        ("This job is only open to residents of CA or WA.", False),
        ("Open to Texas residents only.", True),
    ],
)
def test_mode(line, ok):
    reason = exclude_reason(
        ad("Fully remote. " + line),
        scope.model_copy(update={"work_mode": "remote"}),
        datetime.now(UTC),
        30,
    )
    assert (reason is None) == ok


@pytest.mark.parametrize(
    "phrase,labels",
    [
        ("SQL and Python are both required.", {"SQL", "Python"}),
        ("SQL and Python are preferred.", {"SQL", "Python"}),
        ("SQL is not required, although preferred.", {"SQL"}),
        ("SQL and Python were required last year.", set()),
        ("SQL used to be required. It is no longer needed.", set()),
        ("We don't require SQL or Python.", set()),
        ("SQL is required. This requirement is waived for junior candidates.", set()),
        ("SQL is required. This is waived for junior hires.", set()),
        ("SQL is required unless you are a junior analyst.", set()),
        ("Python is not a prerequisite.", set()),
        ("SQL is not a requirement.", set()),
        ("You will need SQL, but Python is optional.", {"SQL"}),
        ("SQL is mandatory for the senior role only.", set()),
        ("SQL is required only for the client team.", set()),
        ("Our customer needs SQL, not our analysts.", set()),
        ("Only the manager must know SQL.", set()),
        ("SQL or Python is a must.", {"SQL", "Python"}),
        ("We require SQL or Python. Excel is preferred.", {"SQL", "Python", "Microsoft Excel"}),
        ("We require SQL or Python and Git.", {"SQL", "Python", "Git"}),
        ("We require Python and SQL or Tableau.", {"SQL", "Python", "Tableau"}),
        ("You must know SQL. No Python is required.", {"SQL"}),
        ("We require SQL and Python. Java is optional.", {"SQL", "Python"}),
        ("SQL is required. Python is a plus.", {"SQL", "Python"}),
        ("SQL is mandatory, Python is nice to have.", {"SQL", "Python"}),
        ("You must be proficient in either SQL or Python.", {"SQL", "Python"}),
        ("You must have a driver's license. We use SQL.", set()),
        ("Must know SQL and be available in Boston or Austin.", {"SQL"}),
        ("SQL and Python required. Junior candidates are exempt from Python.", {"SQL"}),
        ("SQL is required. Python is required only for managers.", {"SQL"}),
        ("SQL is a must. It is not needed for this role.", set()),
    ],
)
def test_skills(phrase, labels):
    p = ad(phrase, "Junior Data Analyst")
    m = analyse_market(
        scope, [(p, local_review(scope, p))], at=datetime.now(UTC), window_days=30, incomplete=False
    )
    got = set(m.recommendations.skills)
    assert got == labels


@pytest.mark.parametrize(
    "prefix",
    [
        "",
        "Salary: ",
        "Full time. ",
        "Job type: full-time ",
        "Location: Bengaluru JobType: Full-Time ",
        "Full-time - ",
        "Full-time | ",
        "Full-time: ",
    ],
)
def test_explicit_pay_quote(prefix):
    quote = "\u20b912,00,000 - \u20b918,00,000 a year"
    p = ad(prefix + quote + " Join our analytics team.").model_copy(
        update={"locations": ["Bengaluru, Karnataka"]}
    )
    review = ground_review(Extraction(posting_id="id", relevant=True, pay_quote=quote), p, "in")
    o = observe_pay(p, review, "in", location="Bengaluru")
    assert o.annual == 1500000


@pytest.mark.parametrize(
    "line,proposed,want",
    [
        ("SQL is required. This requirement is waived for junior candidates.", [], []),
        ("SQL is required. This requirement is waived for junior candidates.", ["SQL"], []),
        ("SQL is not required.", [], []),
        ("SQL is a must. It is not needed for this role.", [], []),
        ("SQL and Python required. Junior candidates are exempt from Python.", ["SQL"], ["SQL"]),
        ("SQL and Python are required.", ["SQL", "Python"], ["SQL", "Python"]),
        ("We require Python and either SQL or Tableau.", ["Python"], ["Python"]),
        ("We require SQL or Python.", [], ["Python", "SQL"]),
        ("You must be proficient in either SQL or Python.", [], ["Python", "SQL"]),
    ],
)
def test_proposal(line, proposed, want):
    p = ad(line, "Junior Data Analyst")
    rejection = {}
    raw = Extraction(
        posting_id="id",
        relevant=True,
        skills=[SkillMention(label=s, quote=line, requirement="required") for s in proposed],
    )
    checked = ground_review(raw, p, "us", rejection)
    m = analyse_market(
        scope, [(p, checked)], at=datetime.now(UTC), window_days=30, incomplete=False
    )
    if "and either" in line:
        assert "Python" in m.recommendations.skills
    else:
        assert sorted(m.recommendations.skills) == sorted(want)


@pytest.mark.parametrize(
    "phrase,wanted",
    [
        ("We require SQL or Python.", True),
        ("SQL and Python are required.", False),
        ("You must know SQL and Python and be based in Texas or Oklahoma.", False),
        ("We require SQL and Python. Austin or Houston preferred.", False),
        ("You must know SQL and Python for individual or team tasks.", False),
        ("We require Python and SQL or Tableau.", False),
        ("We require SQL or Python and Git.", False),
        ("SQL and Python are mandatory for US or UK clients.", False),
    ],
)
def test_connectors(phrase, wanted):
    p = ad(phrase)
    m = analyse_market(
        scope, [(p, local_review(scope, p))], at=datetime.now(UTC), window_days=30, incomplete=False
    )
    options = [
        f.statement
        for f in m.findings
        if f.id.startswith("requested_skill_") and "as a choice of" in f.statement
    ]
    if "SQL or Python and Git" in phrase or "Python and SQL or Tableau" in phrase:
        assert len(options) == 2
        assert any(
            "1 required" in f.statement for f in m.findings if f.id.startswith("requested_skill_")
        )
    else:
        assert bool(options) == wanted
    assert {"SQL", "Python"} <= set(m.recommendations.skills)


@pytest.mark.parametrize(
    "reply,city",
    [
        ("Dallas, Texas please", "Dallas"),
        ("Austin TX please", "Austin"),
        ("Definitely Austin, TX", "Austin"),
        ("San Antonio", "San Antonio"),
        ("Austin, TX. Sorry, Dallas, TX.", "Austin"),
        ("Austin, TX. Sorry, Dallas, TX.", "Dallas"),
        ("Austin, TX. I meant Dallas, TX.", "Austin"),
        ("Austin, TX. On second thought Dallas, TX.", "Austin"),
        ("Austin, TX. Use Dallas, TX instead.", "Austin"),
        ("Austin, TX is my last choice, use Houston, TX.", "Austin"),
        ("Not Austin, TX. Dallas, TX instead.", "Austin"),
        ("Anywhere other than Austin, TX", "Austin"),
        ("Anywhere but Austin, TX", "Austin"),
        ("No preference between Austin, TX and Dallas, TX", "Austin"),
        ("Austin, TX / Houston, TX", "Austin"),
        ("Austin, TX. Dallas, TX.", "Austin"),
        ("Austin, TX. Dallas, TX.", "Dallas"),
        ("Either Austin or San Antonio", "Austin"),
        ("Probably Austin, TX, but I am unsure", "Austin"),
        ("Somewhere in Texas, I have no clue", "Austin"),
        ("I don't know yet", "Austin"),
        ("Choose a city for me", "Austin"),
        ("The whole state please", "Austin"),
    ],
)
def test_reply(tmp_path, monkeypatch, reply, city):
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
        if (city == "Dallas" and reply == "Austin, TX. Sorry, Dallas, TX.") or reply in {
            "Dallas, Texas please",
            "Austin TX please",
            "Definitely Austin, TX",
            "San Antonio",
        }:
            assert {row[0] for row in calls} == {city + ", Texas"}
        else:
            assert not calls


@pytest.mark.parametrize(
    "phrase,filters",
    [
        ("postings from the last three weeks", {"days": 21}),
        ("the last 10 calendar days", {"days": 10}),
        ("posted in the last 72h", {"days": 3}),
        ("applications close in 15 days", {}),
        ("posted within 14 days, 30 days for onboarding", {"days": 14}),
        ("three weeks of vacation", {}),
        ("five days of paid sick leave", {}),
        ("2 weeks maternity leave", {}),
        ("30-day probation period", {}),
        ("2 days per month in the office", {}),
        ("hybrid, two days a month on site", {"work_mode": "hybrid"}),
        ("10 days of paid time off", {}),
        ("salary in Indian rupees", {"currency": "INR"}),
        ("report in British pounds", {"currency": "GBP"}),
        ("all pay in US dollars", {"currency": "USD"}),
        ("pay expressed in Canadian dollars", {"currency": "CAD"}),
        ("salaries quoted in EUR", {"currency": "EUR"}),
        ("show pay in pounds sterling", {"currency": "GBP"}),
        ("salary figures in GBP", {"currency": "GBP"}),
        ("remote positions only", {"work_mode": "remote"}),
        ("work remotely only", {"work_mode": "remote"}),
        ("in-office only", {"work_mode": "onsite"}),
        ("100% WFH", {"work_mode": "remote"}),
        ("only senior roles", {"seniority": "senior"}),
        ("mid career only", {"seniority": "mid"}),
        ("entry level jobs", {"seniority": "junior"}),
        ("staff level", {"seniority": "staff"}),
        ("posted last 2 weeks, plus 15 days of PTO", {"days": 14}),
        ("remote, 14 days, INR", {"days": 14, "work_mode": "remote", "currency": "INR"}),
        ("posted last week, 4 weeks of vacation", {"days": 7}),
    ],
)
def test_filters(tmp_path, monkeypatch, phrase, filters):
    proposal = scope.model_copy(update=filters)
    calls = mock(monkeypatch, proposal)
    with open_runtime(tmp_path, live=True, search=True, assessment=True) as app:
        r = app.start("Data Analyst, Austin, Texas, " + phrase)
        assert calls, phrase
        assert r.scope == proposal
        if "days" in filters:
            assert {row[2] for row in calls} == {filters["days"]}


@pytest.mark.parametrize(
    "tail,expected",
    [
        ("Annual salary: $110,000 for Austin, Texas.", 75000),
        ("Annual salary: $110,000 for Dallas only.", 74000),
        ("For Dallas, annual salary: $110,000.", 74000),
        ("Annual salary: $110,000. This rate applies to Dallas only.", 74000),
        ("Monthly pay: $6,000. Paid for the first quarter of every year.", 73000),
        ("Monthly pay: $6,000. Paid for three months each year.", 73000),
        ("Annual salary: $110,000 (base $60,000 plus $50,000 bonus).", 74000),
        ("Annual salary: $110,000 including bonus.", 74000),
        ("Annual salary: $110,000. Of that, $50,000 is a bonus.", 74000),
        ("Salary: 11 LPA with 20% variable pay.", 740000),
        ("Salary: 11 LPA. This is the total CTC.", 740000),
        ("Salary: 11 LPA (CTC).", 740000),
        ("Salary: 11 LPA.", 750000),
        ("Fully remote. This role is not open to Texas residents.", None),
        ("Fully remote. Only candidates residing in California may apply.", None),
        ("Fully remote. We are not hiring in Texas.", None),
        ("Fully remote. Only residents of Texas may apply.", True),
        ("SQL is required. This requirement is waived for junior candidates.", []),
        ("We require Python and either SQL or Tableau.", ["Python"]),
        ("SQL and Python required. Junior candidates are exempt from Python.", ["SQL"]),
        ("SQL is a must. It is not needed for this role.", []),
        ("You must be proficient in either SQL or Python.", ["SQL", "Python"]),
        ("SQL is preferred. Python required.", ["SQL", "Python"]),
    ],
)
def test_report(tmp_path, monkeypatch, tail, expected):
    published, median = publish(tmp_path, monkeypatch, tail, mixed=True)
    n = published["run_notes"]["accepted_ads"]
    rec = published["recommendations"]
    f = {x["id"]: x for x in published["insights"]}
    if tail.startswith("Fully remote"):
        assert n == (16 if expected else 0)
    elif isinstance(expected, list):
        if "Python and either" in tail:
            assert set(rec["skills"]) == {"Python", "SQL", "Tableau"}
            assert "16 required" in next(
                x["statement"]
                for k, x in f.items()
                if k.startswith("requested_skill_") and x["statement"].startswith("Python ")
            )
        else:
            assert set(expected) == set(rec["skills"])
    else:
        assert n == 16 and f["recent_7d"]["value"] == 6
        assert median["value"] == expected


def publish(tmp_path, monkeypatch, tail, *, mixed):
    india = "LPA" in tail
    remote = tail.startswith("Fully remote")
    skill = not ("salary" in tail.lower() or "pay:" in tail.lower())
    loc = "Bengaluru" if india else scope.location
    country = "in" if india else "us"
    region = ["India", "Karnataka", loc] if india else ["United States", "Texas", "Austin"]
    proposed = scope.model_copy(
        update={"location": loc, "country": country, "work_mode": "remote" if remote else None}
    )
    calls = mock(monkeypatch, proposed)

    def review(self, payload):
        return ModelResult(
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
        )

    monkeypatch.setattr(ChatModels, "extract", review)

    def fetch(self, q, page):
        calls.append((q.location, q.country, q.days))
        rows = []
        for i in range(16):
            line = (
                tail
                if (not mixed or i == 15 or skill or remote)
                else (
                    f"Salary: INR {6 + i * 0.2:.1f} LPA."
                    if india
                    else f"Annual salary: ${60000 + i * 2000}."
                )
            )
            rows.append(
                Adzuna._parse(
                    {
                        "id": str(i),
                        "title": "Junior Data Analyst",
                        "description": line,
                        "location": {"area": region},
                        "company": {"display_name": "Employer " + str(i)},
                        "contract_time": "full_time",
                        "created": (datetime.now(UTC) - timedelta(days=i + 1, hours=1)).isoformat(),
                        "redirect_url": f"https://www.adzuna.com/details/{500 + i}",
                    },
                    country,
                )
            )
        return ProviderPage(postings=rows, returned_rows=16, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=16)
    ) as app:
        r = app.start(
            f"Data Analyst, {loc}" + (", remote only" if remote else ""), review_search_plan=True
        )
        assert not calls and r.stage == "search_plan_interrupt"
    with open_runtime(
        tmp_path, live=True, search=True, assessment=True, limits=Limits(target=16)
    ) as app:
        v = app.review_plan(r.run_id, r.interrupt_id, ApprovePlan(action="approve"))
        assert v.run_id == r.run_id and calls
        b = app.brief(r.run_id)
        j = json.loads(app.export(r.run_id, "json"))
        md = app.export(r.run_id, "md")
        answer = BriefAssistant().answer(b, "What is the median salary?", use_ai=False)
    url = "/api/v1/live/runs/" + r.run_id
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as client:
        assert client.get(url + "/brief").json() == j
        assert client.get(url + "/export/md").content == md.encode()
        f = {x["id"]: x for x in j["insights"]}
        result = f["pay_median"]
        if result["value"] is not None:
            detail = client.get(url + "/evidence/pay_median").json()["postings"]
            assert len(detail) == result["support_count"]
            assert f"{result['value']:,.0f}" in md
            assert "pay_median" in answer.finding_ids
    return j, result


@pytest.mark.parametrize(
    "tail,expected",
    [
        ("Monthly pay: $6,000. Paid for the first quarter of every year.", 18000),
        ("Monthly pay: $6,000. Paid for three months each year.", 18000),
        ("Monthly pay: $6,000. Paid for the entire year.", 72000),
        ("Annual salary: $110,000 (base $60,000 plus $50,000 bonus).", None),
        ("Annual base salary: $60,000 plus $50,000 bonus.", 60000),
        ("Annual salary: $110,000. This rate applies to Dallas only.", None),
        ("Salary: 11 LPA. This is the total CTC.", None),
        ("Salary: 11 LPA (CTC).", None),
        ("Salary: 15 LPA (12 fixed + 3 variable).", None),
    ],
)
def test_repeated_qualification(tmp_path, monkeypatch, tail, expected):
    published, median = publish(tmp_path, monkeypatch, tail, mixed=False)
    assert median["value"] == expected
    assert published["pay_benchmark"]["status"] == ("supported" if expected else "insufficient")


def test_assumed_hours_remain_directional(tmp_path, monkeypatch):
    j, median = publish(tmp_path, monkeypatch, "Full time. Hourly rate: $45.", mixed=False)
    assert median["value"] == 93600
    assert median["confidence"] == "Low"
    assert j["pay_benchmark"]["status"] == "directional"
    assert "2,080" in j["recommendations"]["salary_note"]
