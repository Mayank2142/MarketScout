"""Quiesced shared workspace snapshots. Restore only to a fresh, locked-down directory."""
import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from . import policy
from .contracts import Contract
from .shared import single_web_worker

BASE = {"projects.db", "accounts.db"}
PAIR = {"evidence.db", "checkpoints.db"}


class Removals(Contract):
    runs: list[UUID]
    projects: list[UUID]
    drafts: list[UUID]
    watches: list[UUID]


def _digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy(src, dst):
    if src.is_symlink() or not src.is_file():
        raise ValueError("Invalid database path.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.touch(exist_ok=False)
    with closing(sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)) as origin, closing(
        sqlite3.connect(dst)
    ) as db:
        origin.backup(db)
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)] or db.execute(
            "PRAGMA foreign_key_check"
        ).fetchone():
            raise ValueError("Database verification failed.")


def _validate(names):
    allowed = BASE | PAIR
    fixtures = {"search-fixtures/" + f for f in PAIR}
    if policy.OFFLINE_TESTS:
        allowed |= fixtures
    if not BASE <= names <= allowed or len(names & PAIR) == 1 or len(names & fixtures) == 1:
        raise ValueError("Incomplete or unsupported database set.")


def backup(root, target):
    root, target = Path(root).resolve(), Path(target).resolve()
    if target.is_relative_to(root) or not root.is_dir():
        raise ValueError("Choose an existing shared directory and a separate new backup.")
    with single_web_worker(root):
        names = {p.relative_to(root).as_posix() for p in root.rglob("*.db")}
        _validate(names)
        with closing(sqlite3.connect((root / "accounts.db").as_uri() + "?mode=ro", uri=True)) as db:
            if db.execute("SELECT 1 FROM dispatch WHERE state IN ('running','queued','cancelling')").fetchone():
                raise ValueError("Drain queued and active actions first.")
        target.mkdir(parents=True, mode=0o700)
        hashes = {}
        for name in sorted(names):
            _copy(root / name, target / name)
            hashes[name] = _digest(target / name)
        manifest = {"format": 1, "created": datetime.now(UTC).isoformat(), "files": hashes}
        (target / "snapshot.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        return manifest


def restore(snapshot, target, removals: Removals):
    snapshot, target = Path(snapshot).resolve(), Path(target).resolve()
    manifest = json.loads((snapshot / "snapshot.json").read_bytes())
    hashes = manifest["files"]
    if manifest["format"] != 1 or target.is_relative_to(snapshot):
        raise ValueError("Invalid snapshot or destination.")
    _validate(set(hashes))
    target.mkdir(parents=True, mode=0o700)
    marker = target / "RESTORE_INCOMPLETE"
    marker.touch()
    for name, expected in hashes.items():
        src = snapshot / name
        if not src.resolve().is_relative_to(snapshot) or _digest(src) != expected:
            raise ValueError("Snapshot checksum mismatch.")
        _copy(src, target / name)
    # Never resurrect keys, memberships, published links, or active credentials.
    with closing(sqlite3.connect(target / "accounts.db")) as db, db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("DELETE FROM sessions")
        db.execute("UPDATE accounts SET enabled=0")
        db.execute("UPDATE watches SET next_slot=NULL,remaining=0,paused=1")
        for watch in removals.watches:
            db.execute("DELETE FROM watches WHERE id=?", (str(watch),))
        for run in removals.runs:
            key = (str(run),)
            db.execute("DELETE FROM captures WHERE run=?", key)
            db.execute("DELETE FROM signal_reviews WHERE run_id=?", key)
    with closing(sqlite3.connect(target / "projects.db")) as db, db:
        db.execute("DELETE FROM members")
        db.execute("DELETE FROM review_links")
        for project in removals.projects:
            for table in ("decisions", "discussion", "studio_drafts"):
                db.execute(f"DELETE FROM {table} WHERE project=?", (str(project),))
            db.execute("DELETE FROM projects WHERE id=?", (str(project),))
        for project in removals.drafts:
            db.execute("DELETE FROM studio_drafts WHERE project=?", (str(project),))
        for run in removals.runs:
            for ident, data in db.execute("SELECT id,data FROM projects").fetchall():
                item = json.loads(data)
                markets = [m for m in item["markets"] if m["run_id"] != str(run)]
                if markets != item["markets"]:
                    item.update(markets=markets, revision=item["revision"] + 1)
                    db.execute("UPDATE projects SET data=?,revision=? WHERE id=?",
                               (json.dumps(item), item["revision"], ident))
    for name in hashes:
        if name.endswith("evidence.db"):
            with closing(sqlite3.connect(target / name)) as db, db:
                for run in removals.runs:
                    db.execute("UPDATE runs SET manifest_json=json_set(manifest_json,'$.revoked_utc',?) "
                               "WHERE run_id=?", (datetime.now(UTC).isoformat(), str(run)))
    (target / "STOP_LIVE").touch()
    marker.unlink()
    return sorted(hashes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("backup", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--removals", type=Path)
    args = parser.parse_args()
    if args.command == "backup":
        backup(args.source, args.destination)
    else:
        if not args.removals:
            parser.error("Supply the current independent removals ledger.")
        restore(args.source, args.destination, Removals.model_validate_json(args.removals.read_bytes()))
    print("Database set verified.")


if __name__ == "__main__":
    main()
