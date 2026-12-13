"""Cases written separately from the assessment reproductions. No provider requests."""

from datetime import UTC, datetime

import httpx
import pytest

from scout.analysis import ground_review, local_review
from scout.contracts import Extraction, HiringRequest, Posting, SkillMention
from scout.graph import catalog_intake
from scout.grounding import exclude_reason
from scout.salary import observe_pay

SCOPE = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("Unexpected HTTP"))


def posting(description, title="Data Analyst", **values):
    return Posting(
        posting_id="row",
        source_id="ad",
        title=title,
        description=description,
        locations=["Austin, Texas"],
        **values,
    )


@pytest.mark.parametrize(
    ("schedule", "annual", "reason"),
    [
        ("Seasonal. 28 hours a week, 36 paid weeks per year.", 40320, None),
        ("32 hours per week. 49 wks/yr.", 62720, None),
        ("32 hours per week. 4 weeks paid vacation.", 66560, None),
        ("28 h/wk. Seasonal.", None, "unverified_paid_weeks"),
        ("28 h/wk. 40 to 44 weeks a year.", None, "variable_paid_weeks"),
        ("28 h/wk. 40 weeks per year, 42 weeks per year.", None, "conflicting_paid_weeks"),
        ("28 h/wk. 53 weeks a year.", None, "unverified_paid_weeks"),
        ("42 paid weeks per year.", None, "unverified_weekly_hours"),
        ("28 h/wk. 32 - 38 weeks per year.", None, "variable_paid_weeks"),
    ],
)
def test_paid_schedule(schedule, annual, reason):
    ad = posting("Full-time. Hourly pay: $40. " + schedule)
    value = observe_pay(ad, local_review(SCOPE, ad), "us")
    assert value.disclosed
    assert (value.annual, value.reason) == (annual, reason)
    if annual:
        assert value.weekly_hours * value.paid_weeks * 40 == annual


@pytest.mark.parametrize(
    ("claim", "reason"),
    [
        ("Annual pay: $110k (max).", "one_sided"),
        ("Annual salary: $110k (inclusive of equity).", "inclusive_package"),
        ("Annual pay: $110k, including performance incentives.", "inclusive_package"),
        ("Full-time. Hourly pay: $55. 32 h/wk. Seasonal.", "unverified_paid_weeks"),
    ],
)
def test_structured_pay_cannot_override_exclusions(claim, reason):
    ad = posting(
        claim,
        salary_min=110000,
        salary_max=110000,
        salary_currency="USD",
        salary_period="annual",
        salary_predicted=False,
    )
    obs = observe_pay(ad, local_review(SCOPE, ad), "us")
    assert obs.disclosed and obs.annual is None and obs.reason == reason


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Python was essential for our previous stack.", "mentioned"),
        ("Python will be required after promotion.", "mentioned"),
        ("Python required if promoted to lead.", "mentioned"),
        ("Python is needed only for internal transfers.", "mentioned"),
        ("Python preferred for vendors, not applicants.", "mentioned"),
        ("Python is not necessary but still preferred.", "preferred"),
        ("Python is not required, yet would be a plus.", "preferred"),
        ("Python and SQL are desired.", "preferred"),
        ("Required skills include Excel and Python.", "required"),
        ("You must be comfortable with Python.", "required"),
    ],
)
def test_current_requirements(text, expected):
    ad = posting(text)
    local = local_review(SCOPE, ad)
    assert next(s.requirement for s in local.skills if s.label == "Python") == expected
    rejected = {}
    proposed = Extraction(
        posting_id=ad.posting_id,
        relevant=True,
        skills=[
            SkillMention(
                label="Python",
                quote=text,
                requirement="required" if expected == "mentioned" else expected,
            )
        ],
    )
    verified = ground_review(proposed, ad, "us", rejected)
    assert next(s.requirement for s in verified.skills if s.label == "Python") == expected
    assert rejected == ({"request_not_supported_in_context": 1} if expected == "mentioned" else {})


@pytest.mark.parametrize(
    "title", ["Data Analyst Recruiter", "Data Analyst Trainer", "Financial Analyst"]
)
def test_recruitment_or_different_family(title):
    assert not local_review(SCOPE, posting("Data Analyst. SQL required.", title)).relevant


@pytest.mark.parametrize(
    ("text", "mode", "accepted"),
    [
        ("Remote job. Applicants must reside in WA.", None, False),
        ("Remote job. Applicants must be located in Texas.", "remote", True),
        ("Remote role. Residents of Oregon only.", "remote", False),
        ("In-person position in Austin.", "onsite", True),
    ],
)
def test_residency(text, mode, accepted):
    scope = SCOPE.model_copy(update={"work_mode": mode})
    assert (exclude_reason(posting(text), scope, datetime.now(UTC), 30) is None) == accepted


def test_hierarchy_beats_conflicting_city_display():
    ad = posting("SQL required.", location_area=["United States", "Minnesota", "Austin"])
    assert exclude_reason(ad, SCOPE, datetime.now(UTC), 30) == "location_mismatch"


@pytest.mark.parametrize(
    ("words", "key", "value"),
    [
        ("last 9d", "days", 9),
        ("the past 8 calendar days", "days", 8),
        ("pay should be in GBP", "currency", "GBP"),
        ("for freshers", "seniority", "junior"),
        ("new grads only", "seniority", "junior"),
        ("in-person only", "work_mode", "onsite"),
        ("must work at the office", "work_mode", "onsite"),
        ("results in EUR", "currency", "EUR"),
    ],
)
def test_local_positive_intake(words, key, value):
    result = catalog_intake({"request": "Data Analyst in Austin TX USA, " + words, "exchanges": []})
    assert result.payload["scope"][key] == value
    assert result.payload["scope"]["location"] == "Austin, Texas"
