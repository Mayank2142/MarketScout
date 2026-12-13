from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.contracts import HiringRequest, Posting, Translation
from scout.discovery import draft
from scout.graph import _scope_questions, fixture_intake
from scout.grounding import exclude_reason
from scout.india import METROS
from scout.runtime import open_runtime
from scout.salary import explicit_pay
from scout.shared import SharedError

DISCOVERY = [
    ("पुणे में डेटा विश्लेषक की नौकरी दिखाओ", "Data Analyst, Pune, India"),
    ("मुंबई में वित्तीय विश्लेषक", "Financial Analyst, Mumbai, India"),
    ("बेंगलुरु में सॉफ्टवेयर इंजीनियर", "Software Engineer, Bengaluru, India"),
    ("नई दिल्ली में प्रोडक्ट मैनेजर पिछले ३० दिन", "Product Manager, New Delhi, India, past 30 days"),
    ("दिल्ली एनसीआर में सिविल इंजीनियर", "Civil Engineer, Delhi NCR, India"),
    ("भारत में रिमोट डेटा एनालिस्ट", "Data Analyst, India, remote"),
    ("Gurgaon mein finance analyst ki jobs dikhao", "Financial Analyst, Gurugram, India"),
    ("Bangalore mein senior SDE pichle 14 din", "senior Software Engineer, Bengaluru, India, past 14 days"),
    ("Noida mein product manager chahiye INR", "Product Manager, Noida, India, INR"),
    ("Pune me data analyst remote only", "Data Analyst, Pune, India, remote"),
]
UNCLEAR = ["दिल्ली या मुंबई में डेटा एनालिस्ट", "पुणे में इंजीनियर", "Noida mein analyst",
           "Product Manager nahi Data Analyst Pune", "Developer ka salary", "Mumbai data analyst 125 USD"]


@pytest.mark.parametrize(("original", "expected"), DISCOVERY)
def test_india_discovery(original, expected):
    assert draft(original)["draft"] == expected


@pytest.mark.parametrize("question", UNCLEAR)
def test_unclear_language_never_dispatches(question):
    with pytest.raises(SharedError):
        draft(question)


def test_gemini_is_explicit_and_checked_for_drift(tmp_path, monkeypatch):
    base = "http://127.0.0.1"
    headers = {"Origin": base, "X-Scout-Request": "1"}
    with TestClient(create_app(tmp_path), base_url=base) as web:
        calls = []
        body = {"question": DISCOVERY[8][0], "use_gemini": True}

        def translate(question, reserve):
            calls.append(question)
            return Translation(question=DISCOVERY[8][1] if len(calls) == 1 else "Product Manager, Pune, India, INR")

        monkeypatch.setattr(web.app.state.scout.assistant, "translate", translate)
        assert web.post("/api/v1/fixture/discovery", json=body, headers=headers).status_code == 403
        assert not calls
        path = "/api/v1/live/discovery"
        assert web.post(path, json=body, headers=headers).json()["draft"] == DISCOVERY[8][1]
        assert web.post(path, json=body, headers=headers).status_code == 422
        assert not web.app.state.scout._runtimes


def test_metro_is_explicit_and_city_does_not_match_the_state(tmp_path):
    def rejection(city, scope, description=""):
        ad = Posting(posting_id="1", source_id="1", title="Data Analyst",
                     locations=[city, "Delhi" if city == "New Delhi" else "Haryana", "India"],
                     description=description)
        return exclude_reason(ad, scope, datetime.now(UTC), 30)

    scope = HiringRequest(country="in", location="Delhi", role="Data Analyst")
    assert rejection("New Delhi", scope) == "location_mismatch"
    assert _scope_questions(scope, "Data Analyst in Delhi NCR", [])
    assert _scope_questions(scope, "Data Analyst in New Delhi", [])
    scope.location = "Delhi NCR"
    assert not rejection("Gurugram", scope)
    assert not rejection("New Delhi", scope)
    assert rejection("Pune", scope)
    scope.location = "India"
    scope.work_mode = "remote"
    assert rejection("Gurugram", scope, "Fully remote role.") == "work_mode_region_unverified"
    assert not rejection("Gurugram", scope, "Fully remote role. Work from anywhere in India.")
    assert rejection("Gurugram", scope, "Fully remote role. Remote in Gurugram only.")
    with open_runtime(tmp_path, live=False, search=True) as service:
        result = service.start("Data Analyst, Delhi NCR, India")
        assert result.status == "complete"
        assert {ad.locations[0] for ad, _ in service.store.accepted(result.run_id)} == set(METROS["Delhi NCR"])
    assert fixture_intake({"request": "Data Analyst Delhi and Noida", "exchanges": []}).payload["questions"]


@pytest.mark.parametrize(("text", "low", "high", "period"), [
    ("Salary: ₹12,34,567 per year", 1234567, 1234567, "annual"),
    ("Base salary: INR 1.25 crore per annum", 12500000, 12500000, "annual"),
    ("Salary: 80 lakh to 1.2 crore annually", 8000000, 12000000, "annual"),
    ("Salary: 2 lakh per month", 200000, 200000, "monthly"),
    ("Salary: 12–18 LPA", 1200000, 1800000, "annual"),
    ("Salary: ₹1 crore", 10000000, 10000000, None),
])
def test_local_pay(text, low, high, period):
    item, _ = explicit_pay(text, "in")
    assert (item.currency, item.low, item.high, item.period) == ("INR", low, high, period)


@pytest.mark.parametrize("text", ["CTC 30 LPA", "Salary: USD 2 crore annually", "Salary: 2 crore LPA",
                                  "Salary: ₹1,23,45 per month", "Salary: 20 LPA CTC"])
def test_non_base_or_malformed_pay(text):
    assert explicit_pay(text, "in") is None
