import json

import pytest

from scout.cli import main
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
    assert {path.name for path in dest.iterdir()} == {"brief.json", "brief.md", "conversation.md"}
    brief = store.brief(ident)
    assert brief is not None
    assert json.loads((dest / "brief.json").read_bytes()) == publish_brief(brief).model_dump(mode="json")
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
