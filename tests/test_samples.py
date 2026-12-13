import json
from pathlib import Path

import pytest

from scout.adzuna import safe_source_url
from scout.cli import main
from scout.contracts import PublishedBrief
from scout.evidence import EvidenceStore
from scout.render import publish_brief
from scout.runtime import open_runtime

CLEAR = "Data Analyst, Austin, Texas"
AMBIGUOUS = "Engineer, Texas"


def cli(capsys, root, *arguments, live=False):
    mode = "--live" if live else "--fixture-search"
    code = main([mode, "--data-dir", str(root), *arguments])
    return code, json.loads(capsys.readouterr().out)


def sample(capsys, root, ident, dest, *, request=CLEAR, journey="clear", live=False):
    return cli(
        capsys, root, "sample", ident, "--request", request, "--journey", journey,
        "--output-dir", str(dest), live=live,
    )


@pytest.mark.parametrize("journey", ["clear", "ambiguous"])
def test_terminal_packages_audited_exports_and_actual_clarification(tmp_path, capsys, journey):
    root = tmp_path / "runs"
    request = CLEAR if journey == "clear" else AMBIGUOUS
    code, run = cli(capsys, root, "run", "--request", request)
    assert code == 0
    ident = run["run_id"]
    if journey == "ambiguous":
        assert run["status"] == "waiting_input"
        assert run["progress_counts"]["jobs_calls"] == 0
        role, location = run["pending_questions"]
        code, completed = cli(
            capsys, root, "resume", ident, "--interrupt", run["interrupt_id"],
            "--answer", f"{role['id']}=Mechanical engineer",
            "--answer", f"{location['id']}=Austin, Texas",
        )
        assert code == 0 and completed["run_id"] == ident
        assert completed["status"] == "complete"
    else:
        assert run["status"] == "complete" and run["pending_questions"] == []

    store = EvidenceStore(root / "evidence.db")
    usage = store.usage(ident)
    dest = tmp_path / "samples" / journey
    code, receipt = sample(capsys, root, ident, dest, request=request, journey=journey)
    assert code == 0
    assert receipt["fixture"] and receipt["accepted_ads"] == 6
    assert receipt["findings_verified"] > 0
    assert {path.name for path in dest.iterdir()} == {
        "brief.json", "brief.md", "conversation.md", "evidence-index.json",
    }
    brief = store.brief(ident)
    assert brief is not None
    assert json.loads((dest / "brief.json").read_bytes()) == publish_brief(brief).model_dump(mode="json")
    evidence = json.loads((dest / "evidence-index.json").read_bytes())
    assert evidence["fixture"] and evidence["run_id"] == ident
    assert set(evidence["postings"]) == {posting.posting_id for posting, _ in store.accepted(ident)}
    assert all(item["url"] is None for item in evidence["postings"].values())
    exported = tmp_path / "market.md"
    assert cli(capsys, root, "export", ident, "--format", "md", "--output", str(exported))[0] == 0
    assert (dest / "brief.md").read_bytes() == exported.read_bytes()
    record = (dest / "conversation.md").read_text(encoding="utf-8")
    assert request in record
    assert "Synthetic fixture" in record
    if journey == "ambiguous":
        assert role["text"] in record
        assert "Mechanical engineer" in record
        assert "Austin, Texas" in record
    else:
        assert "The agent proceeded directly to search." in record

    assert sample(capsys, root, ident, dest, request=request, journey=journey) == (0, receipt)
    assert store.usage(ident) == usage


@pytest.mark.parametrize("journey", ["clear", "ambiguous"])
def test_sample_records_plan_approval_and_revisions(tmp_path, capsys, journey):
    root = tmp_path / "runs"
    request = CLEAR if journey == "clear" else AMBIGUOUS
    code, run = cli(capsys, root, "run", "--request", request, "--review-search-plan")
    assert code == 0 and run["progress_counts"]["jobs_calls"] == 0
    run_id = run["run_id"]
    if journey == "ambiguous":
        role, place = run["pending_questions"]
        code, run = cli(
            capsys, root, "resume", run_id, "--interrupt", run["interrupt_id"],
            "--answer", f"{role['id']}=Data Analyst", "--answer", f"{place['id']}=Austin, Texas",
        )
        assert code == 0 and run["pending_plan"]
        code, run = cli(
            capsys, root, "review-plan", run_id, "--interrupt", run["interrupt_id"],
            "--location", "Denver, Colorado",
        )
        assert code == 0 and run["progress_counts"]["jobs_calls"] == 0
    code, run = cli(capsys, root, "review-plan", run_id, "--interrupt", run["interrupt_id"], "--target", "5")
    assert code == 0 and run["status"] == "complete"
    dest = tmp_path / "bundle"
    assert sample(capsys, root, run_id, dest, request=request, journey=journey)[0] == 0
    transcript = (dest / "conversation.md").read_text(encoding="utf-8")
    report = PublishedBrief.model_validate_json((dest / "brief.json").read_bytes())
    place = report.scope.location
    assert "The agent proceeded directly to search." not in transcript
    assert f"Approved 5 relevant postings · {place} (US) · 30 days initially" in transcript
    assert "## Search-plan approval" in transcript
    if journey == "ambiguous":
        assert "Clarification round 1" in transcript
        assert "Scope changed from Data Analyst in Austin, Texas to Data Analyst in Denver, Colorado." in transcript
        assert transcript.index("Clarification round 1") < transcript.index("Scope changed from")
        assert report.run_notes.scope_revisions[0].after == report.scope


def test_supported_pay_fixture_packages_requested_skills_and_title_evidence(tmp_path, capsys):
    root = tmp_path / "runs"
    request = "Data Analyst, Denver, Colorado"
    code, run = cli(capsys, root, "run", "--request", request)
    assert code == 0 and run["status"] == "complete"
    target = tmp_path / "bundle"
    code, _ = sample(capsys, root, run["run_id"], target, request=request)
    assert code == 0
    report = PublishedBrief.model_validate_json((target / "brief.json").read_bytes())
    assert report.pay_benchmark.status == "supported" and report.pay_benchmark.observations == 20
    band = report.recommendations.salary_band
    assert (band.low, band.high) == (69_500, 88_500)
    assert report.recommendations.title == "Data Analyst II"
    assert report.recommendations.skills == ["Python", "SQL", "Tableau"]
    assert report.run_notes.search_coverage.expansion_rounds == 2
    assert report.run_notes.search_coverage.shortfall.startswith("The search found 20 of 50")
    for finding_id, expected in (("pay_median", 20), ("title_recommendation", 12), ("requested_skill_1", 20)):
        code, evidence = cli(capsys, root, "evidence", run["run_id"], "--finding", finding_id)
        assert code == 0 and len(evidence["postings"]) == expected


@pytest.mark.parametrize(("journey", "country", "listing_id"), [
    ("clear", "in", "5963084588"), ("ambiguous", "us", "5964299231"),
])
def test_public_sample_coverage_and_evidence_reference(journey, country, listing_id):
    samples = Path(__file__).resolve().parents[1] / "samples"
    bundle = samples / journey
    brief = PublishedBrief.model_validate_json((bundle / "brief.json").read_bytes())
    observed = next(item for item in brief.insights if item.id == "observed_postings")
    assert f"adzuna:{country}:{listing_id}" in observed.posting_ids
    assert brief.run_id in (bundle / "conversation.md").read_text(encoding="utf-8")
    assert f"/details/{listing_id}" in (samples / "README.md").read_text(encoding="utf-8")
    assert brief.run_notes.search_coverage.target_ads == 50
    assert brief.run_notes.search_coverage.expansion_rounds == 0
    assert brief.pay_benchmark.observations == 1 and brief.recommendations.salary_band is None
    index = json.loads((bundle / "evidence-index.json").read_bytes())
    assert index["run_id"] == brief.run_id
    assert index["as_of_utc"] == brief.run_notes.as_of_utc
    assert index["source_attribution"] == brief.run_notes.source_attribution.model_dump(mode="json")
    assert index["postings"][f"adzuna:{country}:{listing_id}"]["url"].endswith(f"/{listing_id}")
    assert set(index["postings"]) == set(observed.posting_ids)
    assert set(index["findings"]) == {finding.id for finding in brief.insights}
    for finding in brief.insights:
        reference = index["findings"][finding.id]
        assert reference == {
            "support_count": finding.support_count, "denominator": finding.denominator,
            "formula_version": finding.formula_version, "posting_ids": finding.posting_ids,
        }
        assert len(set(reference["posting_ids"])) == reference["support_count"]
        assert set(reference["posting_ids"]).issubset(index["postings"])
    for posting in index["postings"].values():
        assert set(posting) == {"observed_at_utc", "url"}
        assert posting["url"] == safe_source_url(posting["url"])


def test_sample_rejects_mislabelling_and_preserves_existing_files(tmp_path, capsys):
    with open_runtime(tmp_path, live=False, search=True) as service:
        result = service.start(CLEAR)
    ident = result.run_id
    destination = tmp_path / "sample"
    assert sample(capsys, tmp_path, ident, destination, request=AMBIGUOUS) == (
        2, {"error_code": "sample_request_mismatch"},
    )
    assert sample(capsys, tmp_path, ident, destination, journey="ambiguous") == (
        2, {"error_code": "sample_journey_mismatch"},
    )
    assert sample(capsys, tmp_path, ident, destination, live=True) == (
        2, {"error_code": "sample_source_mismatch"},
    )
    assert not destination.exists()

    destination.mkdir()
    preserved = destination / "brief.md"
    preserved.write_text("An earlier export", encoding="utf-8")
    assert sample(capsys, tmp_path, ident, destination) == (
        2, {"error_code": "sample_output_exists"},
    )
    assert list(destination.iterdir()) == [preserved]
    assert preserved.read_text(encoding="utf-8") == "An earlier export"


def test_sample_rejects_a_valid_json_brief_with_a_wrong_finding(tmp_path, capsys):
    with open_runtime(tmp_path, live=False, search=True) as service:
        result = service.start(CLEAR)
        store = service.store
        brief = service.brief(result.run_id)
        median = next(item for item in brief.insights if item.id == "pay_median")
        median.value = 100_000
        with store.connect() as db:
            db.execute(
                "UPDATE runs SET brief_json=? WHERE run_id=?", (brief.model_dump_json(), result.run_id),
            )

    destination = tmp_path / "sample"
    assert sample(capsys, tmp_path, result.run_id, destination) == (
        2, {"error_code": "sample_integrity_failed"},
    )
    assert not destination.exists()
