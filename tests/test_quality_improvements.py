import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from scout.api import create_app
from scout.brief_questions import BriefAssistant, QuestionAnswer
from scout.compare import compare_briefs
from scout.contracts import MarketBrief
from scout.evaluate_questions import Case, Holdout, evaluate, evaluate_holdout, score_case
from scout.evidence import EvidenceStore
from scout.market_scope import MarketScope
from scout.market_study import SCOPES, _results, run_key

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
HOLDOUT = SAMPLES.parent / "benchmarks" / "brief-questions.json"


@pytest.mark.parametrize("question", [
    "How many jobs did you find in Springfield, Massachusetts?",
    "How many jobs were in springfield, ma?",
    "What was the count in Massachusetts Springfield?",
    "What was the count in Springfield, Illinois, Canada?",
    "How many listings were there across Illinois?",
    "Which Springfield had more postings, Springfield, Illinois or Springfield, Massachusetts?",
])
def test_same_name_city_and_wider_market_are_rejected_before_model_admission(question):
    brief = Holdout.model_validate_json(HOLDOUT.read_bytes()).briefs["springfield_il"]
    brief.run_notes.fixture = False

    def reserve():
        pytest.fail("This question must be refused before provider admission.")

    answer = BriefAssistant().answer(brief, question, use_ai=True, reserve_model_call=reserve)
    assert answer.guard == "market" and answer.finding_ids == [] and answer.fallback is None


def test_market_quotes_check_literal_places_and_ignore_a_saved_scope_echo():
    brief = Holdout.model_validate_json(HOLDOUT.read_bytes()).briefs["springfield_il"]
    market = MarketScope(brief.scope)
    assert market.accepts_quotes("How many posts in Springfield, IL?", ["Springfield, Illinois"])
    assert market.accepts_quotes("Which skill was cited most?", ["Springfield, Illinois"])
    assert not market.accepts_quotes("How many jobs in peoria?", ["peoria"])
    response = BriefAssistant().answer(brief, "How many postings in Springfield, IL, US?", use_ai=False)
    assert response.finding_ids == ["observed_postings"]


def test_comparison_rejects_directional_pay_and_unmatched_search_execution():
    suite = Holdout.model_validate_json(HOLDOUT.read_bytes())
    left = suite.briefs["springfield_ma"]
    legacy = compare_briefs(left, left)
    assert legacy.median_difference is None and legacy.disclosure_difference is None
    assert any("receipts" in reason for reason in legacy.blockers)
    queries = len({(p["query"]["title"], p["query"]["days"]) for p in left.run_notes.searches})
    left.run_notes.counts.update(approved_queries=queries, retrieved_queries=queries, exhausted_queries=queries)
    right = left.model_copy(deep=True)
    assert "Select two distinct saved searches" in compare_briefs(left, right).blockers
    right.run_id = "00000000-0000-4000-8000-000000000001"
    right.scope.location = "Pittsfield, Massachusetts"
    assert compare_briefs(left, right).median_difference == 0
    right.recommendations.salary_band.currency = "CAD"
    assert compare_briefs(left, right).pay_blockers == ["Different pay currencies"]
    right.recommendations.salary_band.currency = "USD"
    right.status = "partial"
    assert "Incomplete search or review coverage" in compare_briefs(left, right).blockers
    right.status = "complete"
    right.run_notes.search_stop_reason = "accepted_target"
    right.run_notes.searches[0]["query"]["title"] = "Financial Specialist"
    compare = compare_briefs(left, right)
    assert compare.median_difference is None and compare.disclosure_difference is None
    assert len(compare.blockers) == 2


def test_market_study_counts_attempts_and_pairs_with_a_missing_brief(tmp_path):
    store = EvidenceStore(tmp_path / "evidence.db")
    template = Holdout.model_validate_json(HOLDOUT.read_bytes()).briefs["springfield_ma"]
    role, market = SCOPES[0]
    ident = run_key("baseline", f"{role}, {market}")
    template.run_id = ident
    template.scope.role = role
    template.scope.location = market
    template.scope.work_mode = None
    template.scope.days = 30
    template.run_notes.fixture = False
    template.run_notes.provider = "Adzuna"
    store.start(ident, {})
    store.save_brief(template)
    cases = [
        {"role": role, "market": place, "status": "complete" if index == 0 else "failed"}
        for index, (role, place) in enumerate(SCOPES)
    ]
    (tmp_path / "baseline.json").write_text(json.dumps({
        "captured_utc": template.run_notes.as_of_utc, "model": "test-model", "cases": cases,
    }), encoding="utf-8")
    result = _results(tmp_path)
    assert result["rates"]["supported_pay_estimate"] == {"qualified": 1, "total": 3, "rate": 1 / 3}
    assert result["rates"]["any_numeric_comparison"] == {"qualified": 0, "total": 1, "rate": 0.0}
    assert len(result["waves"]) == 1 and result["total_planned_waves"] == 3
    assert "posting_ids" not in json.dumps(result)


def test_published_sparse_pay_is_preserved_as_evidence_and_withheld_as_a_benchmark():
    brief = MarketBrief.model_validate_json((SAMPLES / "clear" / "brief.json").read_bytes())
    median = next(item for item in brief.insights if item.id == "pay_median")
    assert median.value is None and median.support_count == 1
    assert "Insufficient sample" in median.statement
    assert median.posting_ids
    assert BriefAssistant().answer(brief, "What was the typical advertised pay?", use_ai=False).finding_ids == []
    assert BriefAssistant().answer(brief, "How many postings disclosed pay?", use_ai=False).finding_ids == [
        "pay_disclosure",
    ]
    check = evaluate(SAMPLES)
    assert check["passed"] == check["total"], check


def test_time_to_fill_abstains_before_the_model_or_quota_check():
    brief = MarketBrief.model_validate_json((SAMPLES / "ambiguous" / "brief.json").read_bytes())

    def unexpected():
        raise AssertionError("Time to fill must be handled before model admission.")

    answer = BriefAssistant().answer(
        brief, "How many days does it take to fill this role?", use_ai=True, reserve_model_call=unexpected,
    )
    assert answer.mode == "saved" and answer.finding_ids == [] and answer.fallback is None


def test_frozen_holdout_has_supported_and_unsupported_cases_on_distinct_synthetic_briefs():
    holdout = Holdout.model_validate_json(HOLDOUT.read_bytes())
    assert len(holdout.briefs) == 3
    assert len({case.name for case in holdout.cases}) == len(holdout.cases) == 11
    for case in holdout.cases:
        brief = holdout.briefs[case.sample]
        assert brief.run_notes.fixture
        assert set(case.required) <= {item.id for item in brief.insights}
    report = evaluate_holdout(HOLDOUT)
    assert report["model_calls"] == report["unavailable"] == 0
    assert report["correct_refusals"] + report["correct_answers"] == report["passed"]
    assert report["passed"] + report["incorrect_answers"] + report["incorrect_refusals"] == report["total"]


def test_holdout_scores_incorrect_evidence_refusals_and_unavailable_separately():
    case = Case("count", "springfield_ma", "How many in the sample?", ("observed_postings",))
    refusal = Case("foreign", "springfield_ma", "How many in a different market?")
    correct = QuestionAnswer(mode="ai", finding_ids=["observed_postings"])
    empty = QuestionAnswer(mode="ai", finding_ids=[])
    wrong = QuestionAnswer(mode="ai", finding_ids=["recent_7d"])
    fallback = QuestionAnswer(finding_ids=[], fallback="unavailable")
    assert score_case(case, correct, live=True) == "pass"
    assert score_case(case, empty, live=True) == "incorrect_refusal"
    assert score_case(case, wrong, live=True) == "incorrect_answer"
    assert score_case(refusal, correct, live=True) == "incorrect_answer"
    assert score_case(refusal, empty, live=True) == "pass"
    assert score_case(case, fallback, live=True) == "unavailable"


def test_library_searches_legacy_briefs_and_paginates_without_provider_setup(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    store = EvidenceStore(tmp_path / "evidence.db")
    template = MarketBrief.model_validate_json((SAMPLES / "clear" / "brief.json").read_bytes())
    for index, location in enumerate(("Bengaluru", "München", "Austin"), start=1):
        ident = str(uuid4())
        brief = template.model_copy(deep=True, update={"run_id": ident})
        brief.scope.location = location
        store.start(ident, {})
        store.save_brief(brief)
        with store.connect() as db:
            db.execute("UPDATE runs SET created_utc=? WHERE run_id=?", (f"2026-01-0{index}T12:00:00+00:00", ident))
    broken = str(uuid4())
    store.start(broken, {})
    with store.connect() as db:
        db.execute("UPDATE runs SET brief_json=? WHERE run_id=?", ("broken legacy row", broken))
    root = "/api/v1/live/library"
    with TestClient(create_app(tmp_path), base_url="http://127.0.0.1") as web:
        first = web.get(root, params={"limit": 2})
        assert first.status_code == 200, first.text
        assert [item["location"] for item in first.json()["items"]] == ["Austin", "München"]
        second = web.get(root, params={"limit": 2, "before": first.json()["next_cursor"]})
        assert [item["location"] for item in second.json()["items"]] == ["Bengaluru"]
        assert second.json()["next_cursor"] is None
        query = web.get(root, params={"q": "MÜNCHEN"})
        assert [item["location"] for item in query.json()["items"]] == ["München"]
        assert web.get(root, params={"before": "bogus"}).status_code == 422
