"""Separate post-implementation challenge set. Independent human labels are still needed for external validation."""

import pytest

from scout.analysis import local_review
from scout.contracts import HiringRequest, Posting
from scout.graph import catalog_intake
from scout.salary import observe_pay

SCOPE = HiringRequest(role="Data Analyst", location="Austin, Texas", country="us")


def review(text):
    ad = Posting(posting_id="p", source_id="p", title="Junior Data Analyst", description=text)
    return ad, local_review(SCOPE, ad)


@pytest.mark.parametrize(
    "words,skill",
    [
        ("Our customers must use PostgreSQL.", "PostgreSQL"),
        ("SQL was required for a different role.", "SQL"),
        ("You do not need experience with Git.", "Git"),
        ("Preferred for managers only: Tableau.", "Tableau"),
        ("React.js is necessary for the senior position.", "React"),
        ("Power BI is required for our vendor.", "Power BI"),
        ("Python programming is part of a future training course.", "Python"),
        ("C++ is not a requirement.", "C++"),
    ],
)
def test_avoid_false_promotions(words, skill):
    _, record = review(words)
    assert [(s.label, s.requirement) for s in record.skills] == [(skill, "mentioned")]


@pytest.mark.parametrize(
    "words,skill,level",
    [
        ("Exposure to Tableau is desirable.", "Tableau", "preferred"),
        ("Working knowledge of Git is essential.", "Git", "required"),
        ("Candidates must use React.js.", "React", "required"),
        ("Proficiency in Postgres is necessary.", "PostgreSQL", "required"),
        ("C++ experience would be a plus.", "C++", "preferred"),
        ("PowerBI skills preferred.", "Power BI", "preferred"),
        ("Advanced SQL knowledge is mandatory.", "SQL", "required"),
        ("We require two years of Python experience.", "Python", "required"),
    ],
)
def test_avoid_missed_requests(words, skill, level):
    _, record = review(words)
    assert [(s.label, s.requirement) for s in record.skills] == [(skill, level)]


@pytest.mark.parametrize(
    "words,expected",
    [
        ("Full time. Base pay: $45/hour. Hours per week = 36.", 84240),
        ("Full time. Hourly pay: $24. Weekly hours: 33.5.", 41808),
        ("Salary: $50k to $70k per year plus commission.", 60000),
        ("Monthly base salary: $5,250.", 63000),
        ("Starting salary of $4,500 per month.", None),
        ("Annual salary $71,000 or $74,500 based on grade.", None),
        ("Full time. Hourly pay: $45. Hours: 25 to 37 per week.", None),
        ("Salary: $4,200 per month or less.", None),
    ],
)
def test_salary_decision(words, expected):
    observed = observe_pay(*review(words), "us")
    assert observed.disclosed and observed.annual == expected


@pytest.mark.parametrize(
    "words,country,location,days,currency",
    [
        ("in Phoenix AZ, past three wks, pay in USD", "us", "Phoenix, Arizona", 21, "USD"),
        ("in Manchester (UK), past 96 hours, report in euros", "gb", "Manchester", 4, "EUR"),
        (
            "in Denver (CO), report all salaries in Canadian dollars",
            "us",
            "Denver, Colorado",
            None,
            "CAD",
        ),
        ("in Pune, India, previous fortnight, currency INR", "in", "Pune", 14, "INR"),
    ],
)
def test_equivalent_requests(words, country, location, days, currency):
    result = catalog_intake({"request": "Data Analyst " + words, "exchanges": []}).payload
    assert (
        result.get("scope")
        == HiringRequest(
            role="Data Analyst", country=country, location=location, days=days, currency=currency
        ).model_dump()
    )
