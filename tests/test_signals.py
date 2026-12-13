from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from scout.adzuna import Adzuna
from scout.api import create_app
from scout.contracts import Posting, ProviderPage
from scout.runtime import open_runtime
from scout.signals import deviation, neighbors, network
from scout.trends import Capture, timeline


def test_neighbors_explain_alias_match_and_omit_unrelated_titles():
    assert neighbors("Unknown Specialty") is None
    profile = neighbors("SDE")
    assert profile == neighbors("Software Engineer")
    assert len(profile["roles"]) == 5
    for role in profile["roles"]:
        assert role["title"] != profile["title"]
        assert 0 < role["score"] <= 1 and set(role["shared"]) <= set(profile["skills"])
        assert role["shared"] and not set(role["extra"]).intersection(profile["skills"])


def test_support_thresholds_unique_counts_and_directional_denominators():
    skills = {str(i): ["SQL", "SQL", "Python"] if i < 3 else ["SQL"] for i in range(15)}
    assert network(skills) == [{"a": "Python", "b": "SQL", "first": 3, "second": 15, "ids": ["0", "1", "2"]}]
    skills["2"] = []
    assert not network(skills)
    skills["2"] = ["SQL", "Python"]
    del skills["14"]
    assert not network(skills)


def test_private_reversible_decisions_on_role_and_possible_repost(tmp_path, monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "offline")
    monkeypatch.setenv("ADZUNA_APP_KEY", "offline")

    def fetch(*args):
        ads = [Posting(posting_id=f"ad-{i}", source_id=f"in:{i}", title=title, employer="Example",
                       posted_at=datetime.now(UTC).date().isoformat() + "T00:00:00Z",
                       locations=["Pune", "India"], url="https://www.adzuna.in/details/" + str(i),
                       description="Work on SQL and Python with teams that build business dashboards and review metrics.")
               for i, title in enumerate(("Data Analyst", "Data Analyst", "Data Consultant"))]
        return ProviderPage(postings=ads, total=3, returned_rows=3, exhausted=True)

    monkeypatch.setattr(Adzuna, "fetch_page", fetch)
    with open_runtime(tmp_path, live=True, search=True) as service:
        run = service.start("Data Analyst, Pune, India, past 30 days").run_id
    path = "/api/v1/live/runs/" + run
    headers = {"Origin": "http://127.0.0.1", "X-Scout-Request": "1"}
    with TestClient(create_app(tmp_path), base_url=headers["Origin"]) as client:
        before = client.get(path + "/export/json").content
        data = client.get(path + "/signals").json()
        assert not data["required"] and not data["requirements"] and data["vocabulary"]
        assert "business dashboards" not in str(data)
        assert [i["kind"] for i in data["review"]] == ["pair", "role"]
        url = path + "/signals/review"
        first, second = data["review"]
        for key, choice, code in [(first["key"], "relevant", 422), ("0" * 64, "same", 404),
                                  (first["key"], "same", 200), (second["key"], "unrelated", 200)]:
            res = client.post(url, headers=headers, json={"key": key, "choice": choice})
            assert res.status_code == code
    with TestClient(create_app(tmp_path), base_url=headers["Origin"]) as client:
        assert [i["choice"] for i in client.get(path + "/signals").json()["review"]] == ["same", "unrelated"]
        for choice in ["distinct", "clear"]:
            res = client.post(url, headers=headers, json={"key": first["key"], "choice": choice})
            assert res.json()["review"][0]["choice"] == (None if choice == "clear" else choice)
        assert client.get(path + "/export/json").content == before
        client.app.state.scout.store("live").revoke_report(run)
        assert client.get(path + "/signals").status_code == 404
        assert client.post(url, headers=headers, json={"key": first["key"], "choice": "clear"}).status_code == 404


@pytest.mark.parametrize("change", ["gap", "failed", "short", "complete"])
def test_weekly_checks_need_prior_unbroken_coverage(change):
    start = datetime(2026, 1, 1, tzinfo=UTC)
    rows = []
    for i in range(6):
        when = start + timedelta(days=i * 7 + int(change == "gap" and i == 4))
        rows.append(Capture(when, str(i), "missing" if change == "failed" and i == 2 else None,
                            start=when - timedelta(days=30), size=40 if i < 5 else 90,
                            ids={}, skills={}, pay=20 if i < 5 else 85, median=50000 if i < 5 else 120000))
    result = timeline(rows[1:] if change == "short" else rows, None, rows[-1].time)
    assert len(result["points"][-1].get("checks", [])) == (3 if change == "complete" else 0)
    assert not deviation(41, [40] * 5, 5)
    assert not deviation(1000, [40] * 4, 5)
    assert not deviation(52, [30, 35, 40, 45, 50], 5)
