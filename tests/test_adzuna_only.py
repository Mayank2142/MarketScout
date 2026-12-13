from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from scout import policy
from scout.adzuna import Adzuna
from scout.api import create_app
from scout.contracts import Posting, ProviderPage
from scout.duplicates import review_pairs
from scout.runtime import ProviderSetupError, open_runtime


def posting(key="1", **fields):
    data = {"posting_id": "adzuna:in:" + key, "source_id": "in:" + key, "title": "Data Analyst",
            "description": "Use SQL and Tableau to analyse product metrics with a team of data scientists.",
            "locations": ["Pune", "India"], "employer": "Example Ltd",
            "posted_at": datetime.now(UTC).date().isoformat() + "T00:00:00Z",
            "url": "https://www.adzuna.in/details/" + key}
    return Posting(**{**data, **fields})


@pytest.mark.parametrize(("change", "expected"), [
    ({}, "Possible repost"),
    ({"salary_min": 900000}, "Similar ads with conflicting pay"),
    ({"title": "Product Analyst"}, None), ({"employer": "Another firm"}, None),
    ({"locations": ["Delhi", "India"]}, None), ({"posted_at": "2001-01-01T00:00:00Z"}, None),
    ({"description": "Use SQL to investigate financial data."}, None),
])
def test_labeled_duplicated_posting_pairs(change, expected):
    a = posting()
    b = posting("2", **change)
    rows = [(ad, "accepted") for ad in (a, b)]
    assert [reason for reason, _, _ in review_pairs(rows, [])] == ([expected] if expected else [])


def test_no_live_holdout_even_under_pytest(tmp_path, monkeypatch):
    from scout.evaluate_questions import evaluate_holdout

    with pytest.raises(ValueError, match="offline pytest"):
        evaluate_holdout(tmp_path, live=True)
    monkeypatch.setattr(policy, "OFFLINE_TESTS", False)
    with pytest.raises(ValueError, match="offline pytest"):
        evaluate_holdout(tmp_path)


def test_adzuna_only_blocks_other_sources_and_charges_real_adapter_only(tmp_path, monkeypatch):
    monkeypatch.setattr(policy, "OFFLINE_TESTS", False)
    monkeypatch.setenv("ADZUNA_APP_ID", "offline")
    monkeypatch.setenv("ADZUNA_APP_KEY", "offline")
    monkeypatch.setenv("SCOUT_ADZUNA_MODEL_TRANSFER", "0")
    with pytest.raises(ProviderSetupError):
        open_runtime(tmp_path, live=False, search=True)
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as web:
        assert web.get("/api/v1/fixture/library").status_code == 403
        assert web.get("/api/v1/settings").json()["live_configured"]
        assert web.get("/api/v1/discovery").json() == {"gemini": False, "model_review": False}
        assert web.get("/api/v1/imports").status_code == 404

    def respond(_self, _query, _page):
        first = posting()
        same = posting(salary_min=800000)
        second = posting("2", url=first.url, salary_min=900000)
        return ProviderPage(postings=[first, same, second], total=2, returned_rows=3, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", respond)
    with open_runtime(tmp_path, live=True, search=True) as service:
        run = service.start("Data Analyst, Pune, India, past 30 days")
        report = service.brief(run.run_id)
        notes = report.run_notes
        assert report.status == "partial"
        assert notes.provider == "Adzuna" and not notes.fixture
        assert notes.usage["jobs_calls"] > 0 and notes.usage["model_calls"] == 0
        assert notes.accepted_ads == 1 and notes.counts["pairs_for_review"] >= 2
        assert not report.recommendations.salary_band
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as web:
        path = f"/api/v1/live/runs/{run.run_id}/duplicates"
        review = web.get(path).json()
        assert "snippet" not in review["items"][0]["first"]
        assert {"ID with changed pay", "Shared URL with conflicting pay"} == {r["reason"] for r in review["items"]}
        assert web.get(path + "?offset=-1").status_code == 422
