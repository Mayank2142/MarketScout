import pytest

from scout.adzuna import Adzuna
from scout.cli import main
from scout.compare import compare_briefs
from scout.config import ModelSettings
from scout.contracts import SearchQuery
from scout.graph import catalog_intake
from scout.market_study import SCOPES
from scout.models import ChatModels, ModelError
from scout.ports import ProviderError
from scout.runtime import open_runtime
from scout.salary import pay_benchmark


@pytest.mark.parametrize("flag", ["global", "directory", "shared", "staging"])
def test_stop_before_provider_transport(tmp_path, monkeypatch, flag):
    monkeypatch.setenv("SCOUT_DATA_DIR", str(tmp_path))
    if flag == "global":
        monkeypatch.setenv("SCOUT_DISABLE_LIVE", "1")
    elif flag == "directory":
        (tmp_path / "STOP_LIVE").touch()
    elif flag == "shared":
        monkeypatch.setenv("SCOUT_SHARED_ORIGIN", "https://test.invalid")
        monkeypatch.setenv("SCOUT_SHARED_LIVE", "1")
        (tmp_path / "shared").mkdir()
        (tmp_path / "shared/STOP_LIVE").touch()
    else:
        monkeypatch.setenv("SCOUT_PROFILE", "staging")
    assert main(["--live", "run", "--request", "Data Analyst, Pune, India"]) == 2
    assert not (tmp_path / "evidence.db").exists()
    with pytest.raises(ModelError, match="live_disabled"):
        ChatModels(ModelSettings("test", "gemini-test")).select({})
    jobs = Adzuna("test", "test", frozenset({"in"}))
    try:
        with pytest.raises(ProviderError, match="live_disabled"):
            jobs.fetch_page(SearchQuery(country="in", title="Data Analyst", location="Pune", days=30), 1)
    finally:
        jobs.close()


def test_local_study_and_search_only_do_not_count_model_usage(tmp_path, monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    for role, market in SCOPES:
        result = catalog_intake({"request": f"{role}, {market}", "exchanges": []}).payload
        assert result["scope"]["role"] == role and result["scope"]["location"] == market
    for text in ("Data Analyst, Austin, Texas and Chicago, Illinois", "Registered Nurse Data Analyst, Chicago, Illinois"):
        assert catalog_intake({"request": text, "exchanges": []}).payload["questions"]
    with open_runtime(tmp_path, live=True, search=True, report=False) as service:
        run = service.start("Registered Nurse, Chicago, Illinois", review_search_plan=True)
        assert run.status == "waiting_input"
        assert not any(service.store.usage(run.run_id).values())
        assert service.store.manifest(run.run_id)["model_config"]["adapter"] == "catalog-v1"


def test_salary_cohort_must_belong_to_observed_market(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as service:
        brief = service.brief(service.start("Data Analyst, Pune, India, INR").run_id)
        assert pay_benchmark(brief).status == "supported"
        second = service.brief(service.start("Data Analyst, Indore, India, INR").run_id)
        next(item for item in second.insights if item.id == "pay_disclosure").value = 0
        mismatch = compare_briefs(brief, second)
        assert mismatch.disclosure_difference is None and mismatch.disclosure_blockers
        second.run_notes.versions.formula = "other"
        assert compare_briefs(brief, second).median_difference is None
        for item in brief.insights:
            if item.id in {"pay_median", "pay_q1", "pay_q3"}:
                item.posting_ids[0] = "unrelated"
        assert pay_benchmark(brief).status == "insufficient"


def test_frozen_market_regression(monkeypatch, tmp_path):
    import json
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    from evaluate_markets import evaluate
    sheet = tmp_path / "review.json"
    methods = evaluate(None, "holdout", review_pack=sheet)["methods"]
    result = methods["lexical"]
    assert methods["single"]["incorrect_answers"] == 0
    assert methods["single"]["correct"] == methods["single"]["cases"] == 52
    pack = json.loads(sheet.read_bytes())
    questions = [case for group in pack["sets"] for case in group["questions"]]
    assert len({q["id"] for q in questions}) == len(questions) == 120
    assert all(not q["review_status"] and not q["evidence_ids"] and "acceptable" not in q for q in questions)
    assert result["correct"] == result["cases"] == 120, result["misses"]
    assert result["incorrect_citations"] == result["wrong_market"] == result["unsupported_numbers"] == 0
