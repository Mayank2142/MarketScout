from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from scout.api import create_app
from scout.brief_questions import BriefAssistant, QuestionAnswer
from scout.contracts import MarketBrief
from scout.evaluate_questions import Case, Holdout, evaluate, evaluate_holdout, score_case
from scout.evidence import EvidenceStore

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
HOLDOUT = SAMPLES.parent / "benchmarks" / "brief-questions.json"


def test_published_sparse_pay_is_preserved_as_evidence_and_withheld_as_a_benchmark():
    brief = MarketBrief.model_validate_json((SAMPLES / "clear" / "brief.json").read_bytes())
    median = next(item for item in brief.insights if item.id == "pay_median")
    assert median.value is not None and median.support_count == 1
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
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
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
