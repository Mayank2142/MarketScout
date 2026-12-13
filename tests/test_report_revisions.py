"""Round trip the immutable source and current report without any provider calls."""

import json
import sqlite3
from pathlib import Path

import pytest

from scout import evidence
from scout.evidence import EvidenceStore, InvalidSavedBrief
from scout.render import ReportUnavailable, finding_evidence, render_export
from scout.runtime import open_runtime
from scout.sample import reverify, write_sample

REQUEST = "Data Analyst, Austin, Texas"


def test_v1_layout_upgrade_is_additive(tmp_path):
    path = tmp_path / "evidence.db"
    ddl = (
        Path(evidence.__file__)
        .with_name("schema.sql")
        .read_text()
        .split("CREATE TABLE report_revisions")[0]
    )
    with sqlite3.connect(path) as db:
        db.executescript(ddl + "PRAGMA user_version = 1; COMMIT;")
        db.execute("INSERT INTO runs(run_id,created_utc) VALUES ('legacy','2026')")
    store = EvidenceStore(path)
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
        assert db.execute("SELECT run_id FROM runs").fetchone()[0] == "legacy"
        assert db.execute("SELECT COUNT(*) FROM report_revisions").fetchone()[0] == 0


def test_recheck_pins_the_same_revision_and_preserves_original(tmp_path):
    with open_runtime(tmp_path, live=False, search=True) as app:
        rid = app.start(REQUEST).run_id
        store = app.store
        before = app.brief(rid)
        before.run_notes.versions.normalization = "older"
        before.recommendations.skills = ["Unsupported"]
        with store.connect() as db:
            db.execute(
                "UPDATE runs SET brief_json=? WHERE run_id=?", (before.model_dump_json(), rid)
            )
        original_usage = store.usage(rid)
        original_rows = store.accepted(rid)
        with pytest.raises(ReportUnavailable):
            reverify(store, rid, source="live")
        corrected = reverify(store, rid, source="fixture")
        assert corrected.run_notes.revision.number == 1
        assert corrected.run_notes.revision.parent == 0
        assert "Unsupported" not in corrected.recommendations.skills
        assert store.brief(rid, revision=0) == before
        assert store.accepted(rid, revision=0) == original_rows
        assert reverify(store, rid, source="fixture") == corrected == app.brief(rid)
        assert store.usage(rid) == original_usage
        with pytest.raises(InvalidSavedBrief, match="revision_conflict"):
            store.append_revision(corrected, original_rows)
        with pytest.raises(InvalidSavedBrief, match="revision_not_available"):
            store.brief(rid, revision=2)
        assert "Historical revision 0" in render_export(store, rid, "md", revision=0)
        assert "Verified revision 1" in app.export(rid, "md")
        bundle = tmp_path / "audit"
        write_sample(
            store, rid, request=REQUEST, journey="clear", expected_fixture=True, directory=bundle
        )
        for fmt in ("json", "md"):
            assert (bundle / f"brief.{fmt}").read_bytes() == app.export(rid, fmt).encode()
        saved = json.loads(app.export(rid, "json"))
        assert saved["run_notes"]["revision"]["number"] == 1
        for ident in corrected.recommendations.skill_finding_ids:
            detail = finding_evidence(store, rid, ident)
            expected = next(f for f in corrected.insights if f.id == ident)
            assert {p["posting_id"] for p in detail["postings"]} == set(expected.posting_ids)
        assert store.revoke_report(rid)
        assert store.brief(rid) is None and store.brief(rid, revision=0) is None
        with pytest.raises(ReportUnavailable):
            reverify(store, rid, source="fixture")
