from datetime import UTC, datetime, timedelta

import pytest

from scout.contracts import Extraction, HiringRequest, Posting, SkillMention
from scout.grounding import ground, pre_extract_skills
from scout.metrics import analyse_market, confidence
from scout.salary import explicit_pay, observe_pay

AT = datetime(2026, 12, 12, 12, tzinfo=UTC)
SCOPE = HiringRequest(role="Data Analyst", country="us", location="Austin, Texas")


def row(index, *, description="", age=12, employer="Acme", title="Data Analyst", **fields):
    posting = Posting(
        posting_id=f"p{index:03}",
        source_id=str(index),
        title=title,
        locations=["Austin, Texas"],
        employer=employer,
        description=description,
        posted_at=(AT - timedelta(days=age)).isoformat() if age is not None else None,
        **fields,
    )
    claim = explicit_pay(description, "us")
    return posting, Extraction(
        posting_id=posting.posting_id, relevant=True, skills=pre_extract_skills(description),
        pay_quote=claim[1] if claim else None,
    )


def market(rows, *, scope=SCOPE, incomplete=False, days=30):
    return analyse_market(scope, rows, at=AT, window_days=days, incomplete=incomplete)


def test_hand_calculated_compensation_and_references():
    rows = [
        row(i, salary_min=value, salary_max=value, salary_predicted=False,
            salary_currency="USD", salary_period="annual")
        for i, value in enumerate(range(40_000, 90_000, 10_000))
    ]
    rows.extend([
        row(5, description="Salary: up to $90,000 per year."),
        row(6, salary_min=100_000, salary_max=120_000, salary_predicted=True,
            salary_currency="USD", salary_period="annual"),
        row(7), row(8), row(9),
    ])
    result = market(list(reversed(rows)))
    findings = {finding.id: finding for finding in result.findings}
    disclosure = findings["pay_disclosure"]
    assert disclosure.value == 0.6
    assert disclosure.support_count == 6
    assert disclosure.denominator == 10
    assert [findings[name].value for name in ("pay_q1", "pay_median", "pay_q3")] == [
        50_000, 60_000, 70_000,
    ]
    assert findings["pay_median"].posting_ids == ["p000", "p001", "p002", "p003", "p004"]
    assert result.recommendations.salary_band.low == 50_000
    assert result.recommendations.salary_band.high == 70_000
    assert result.recommendations.salary_band.observations == 5


@pytest.mark.parametrize(("text", "country", "lower", "upper", "currency", "period"), [
    ("Salary: $40,000–$60,000 per year. SQL required.", "us", 40000, 60000, "USD", "annual"),
    ("Salary: INR 5–7 LPA", "in", 500000, 700000, "INR", "annual"),
    ("Salary: ₹60,000 per month", "in", 60000, 60000, "INR", "monthly"),
    ("Salary: from £30k annually", "gb", 30000, None, "GBP", "annual"),
    ("Hourly rate: $45 per hour", "us", 45, 45, "USD", "hourly"),
    ("Annual salary: $100k", "us", 100000, 100000, "USD", "annual"),
    ("Salary: $90k-110k", "ca", 90000, 110000, "CAD", None),
])
def test_salary_units_and_currency(text, country, lower, upper, currency, period):
    evidence, quote = explicit_pay(text, country)
    assert evidence.low == lower
    assert evidence.high == upper
    assert evidence.currency == currency
    assert evidence.period == period
    assert len(quote) <= 200


@pytest.mark.parametrize("text", [
    "Relocation allowance $10,000 per year",
    "Salary: $70,000–$50,000 per year",
    "Salary: -$10,000 per year",
    "Salary: $50,000 per year. Salary: $90,000 per year.",
    "Budget: $90,000 per year",
    "Salary: USD 60k–EUR 90k per year",
    "Salary: $0 per year",
    "Pay: $55,000 USD/month and €30 EUR/hour",
])
def test_ambiguous_invalid_and_non_base_pay_stays_unverified(text):
    assert explicit_pay(text, "us") is None


def test_conversion_requires_verified_period_currency_and_hourly_schedule():
    posting, result = row(
        1, description="Full-time hourly rate: $40 per hour. 37.5 hours per week.",
        contract_time="full_time",
    )
    known = observe_pay(posting, result, "us")
    assert known.annual == 78_000
    assert not known.assumed_hours

    full_time = row(2, description="Hourly rate: $40 per hour.", contract_time="full_time")
    assumed = observe_pay(*full_time, "us")
    assert assumed.annual == 83_200
    assert assumed.assumed_hours

    part_time = row(3, description="Hourly rate: $40 per hour.", contract_time="part_time")
    assert observe_pay(*part_time, "us").reason == "part_time"

    period_unknown = row(4, description="Salary: $90,000")
    uncertain = observe_pay(*period_unknown, "us")
    assert uncertain.disclosed
    assert uncertain.annual is None

    conflicting = row(
        5, description="Salary: $50,000 per year.",
        salary_min=80_000, salary_max=90_000, salary_predicted=False,
        salary_currency="USD", salary_period="annual",
    )
    assert observe_pay(*conflicting, "us").reason == "conflicting_pay_sources"


def test_prediction_cannot_supply_value_but_independent_verified_ad_text_can():
    posting, result = row(
        1, description="Base salary: $100,000 per year.",
        salary_min=250_000, salary_max=250_000,
        salary_predicted=True, salary_currency="USD", salary_period="annual",
    )
    assert observe_pay(posting, result, "us").annual == 100_000
    assert not observe_pay(posting, result.model_copy(update={"pay_quote": "$400,000"}), "us").disclosed
    requested = SCOPE.model_copy(update={"currency": "EUR"})
    findings = {finding.id: finding for finding in market([(posting, result)], scope=requested).findings}
    assert findings["pay_disclosure"].value == 1
    assert findings["pay_median"].value is None


def test_skills_use_full_source_boundaries_and_distinct_posting_ids():
    posting, extraction = row(
        1, description="React.js, JavaScript, PostgreSQL/Postgres, C++, C#, .NET and SQL."
    )
    assert {skill.label for skill in extraction.skills} == {
        "React", "JavaScript", "PostgreSQL", "C++", "C#", ".NET", "SQL",
    }
    dot_only, seed = row(2, description="React.js without any other library.")
    assert [skill.label for skill in seed.skills] == ["React"]
    unsupported = Extraction(posting_id=dot_only.posting_id, relevant=True, skills=[
        SkillMention(label="JavaScript", quote="js"),
        SkillMention(label="Java", quote="Java"),
    ])
    assert ground(unsupported, dot_only).skills == []
    assert not ground(Extraction(
        posting_id=posting.posting_id, relevant=True, skills=[SkillMention(label="Java", quote="Java")],
    ), posting).skills
    result = market([(posting, extraction), (posting, extraction), row(4, description="SQL")])
    postgres = next(item for item in result.findings if "PostgreSQL was mentioned" in item.statement)
    assert postgres.support_count == 1
    assert postgres.denominator == 2


def test_requested_skills_keep_the_strongest_grounded_alias_and_exclude_negated_context():
    first, a = row(1, description="No Python experience required. Postgres is required. PostgreSQL is preferred.")
    a.skills = [
        SkillMention(label="Python", quote="Python experience required", requirement="required"),
        SkillMention(label="PostgreSQL", quote="PostgreSQL is preferred.", requirement="preferred"),
        SkillMention(label="Postgres", quote="Postgres is required.", requirement="required"),
    ]
    second, b = row(2, description="SQL is required, but PostgreSQL is preferred.")
    b.skills = [
        SkillMention(label="SQL", quote="SQL is required", requirement="required"),
        SkillMention(label="Postgres", quote="PostgreSQL is preferred", requirement="preferred"),
    ]
    incidental = row(3, description="Python and SQL are used internally.")
    result = market([(first, a), (second, b), incidental, (first, a)])
    assert result.recommendations.skills == ["PostgreSQL", "SQL"]
    assert result.recommendations.skill_finding_ids == ["requested_skill_1", "requested_skill_2"]
    findings = {finding.id: finding for finding in result.findings}
    postgres = findings["requested_skill_1"]
    assert postgres.posting_ids == ["p001", "p002"] and postgres.denominator == 3
    assert "(1 required, 1 preferred)" in postgres.statement
    assert any("Python was mentioned" in item.statement for item in result.findings)


@pytest.mark.parametrize(("text", "expected"), [
    ("SQL is required and this role does not use Python.", ["SQL"]),
    ("SQL is required and Python is preferred.", ["SQL"]),
    ("SQL and Python are required.", ["Python", "SQL"]),
])
def test_skill_requirement_cues_are_local_to_the_named_skill(text, expected):
    posting, review = row(1, description=text)
    review.skills = [SkillMention(label=name, quote=text, requirement="required") for name in ("SQL", "Python")]
    assert market([(posting, review)]).recommendations.skills == expected


def test_representative_title_ties_and_scope_fallback():
    roles = [
        row(1, title="Data Analyst - Insights"), row(2, title="Data Analyst - Insights"),
        row(3, title="Data Analyst - Reporting"), row(4, title="Data Analyst - Reporting"),
    ]
    result = market(list(reversed(roles)))
    assert result.recommendations.title == "Data Analyst - Insights"
    finding = next(item for item in result.findings if item.id == result.recommendations.title_finding_id)
    assert finding.posting_ids == ["p001", "p002"] and finding.denominator == 4
    role_wins_tie = market([*roles, row(5), row(6)])
    assert role_wins_tie.recommendations.title == SCOPE.role
    fallback = market([row(7, title="Senior Data Analyst"), row(8, title="Senior Data Analyst"), roles[0]])
    assert fallback.recommendations.title == SCOPE.role
    assert fallback.recommendations.title_finding_id is None


def test_outlook_uses_original_cohort_and_rejects_inadequate_coverage():
    original = [row(i, age=18, employer=f"Org {i % 3}") for i in range(33)]
    older = [row(100 + i, age=40, employer=f"Old {i}") for i in range(30)]
    expanded = market(original + older, days=60)
    assert expanded.outlook.assessed
    assert expanded.outlook.label == "Favourable"
    assert expanded.outlook.inputs["dated_ads_in_cohort"] == 33
    assert expanded.outlook.inputs["known_employers"] == 3

    recent = [row(i, age=2, employer=f"Org {i % 15}") for i in range(30)]
    assert market(recent).outlook.label == "Hard to fill"
    limited = market(recent, incomplete=True)
    assert not limited.outlook.assessed
    assert limited.outlook.reason.startswith("Insufficient evidence")

    unknown = [row(i, age=None) for i in range(200, 208)]
    assert not market(recent + unknown).outlook.assessed


def test_confidence_boundary_and_zero_has_nullable_recency():
    assert confidence(50, 0.8) == "High"
    assert confidence(50, 0.799) == "Medium"
    assert confidence(15, 0.5) == "Medium"
    assert confidence(14, 1) == "Low"
    assert confidence(10_000, 1, ceiling="Medium") == "Medium"
    findings = {finding.id: finding for finding in market([]).findings}
    assert findings["observed_postings"].value == 0
    assert findings["recent_7d"].value is None
    assert findings["pay_disclosure"].value is None
