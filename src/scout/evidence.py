import hashlib
import json
import sqlite3
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError

from .contracts import Extraction, MarketBrief, Posting, ProviderPage


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def serialize(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def fingerprint(value) -> str:
    return hashlib.sha256(serialize(value).encode()).hexdigest()


class IncompatibleEvidenceSchema(ValueError):
    pass


class InvalidSavedBrief(ValueError):
    """The stored brief could not be decoded for its run."""


def _layout(db: sqlite3.Connection) -> dict[str, str]:
    return {
        name: " ".join(ddl.split())
        for name, ddl in db.execute(
            "SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT LIKE 'sqlite_%'"
        )
    }


class EvidenceStore:
    def __init__(self, path: Path, *, reserve_outbound: Callable[[str], bool] | None = None):
        self.path = path
        self._reserve_outbound = reserve_outbound
        self.before_commit = None
        path.parent.mkdir(parents=True, exist_ok=True)
        ddl = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with self.connect() as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            existing = _layout(db)
            if version == 0 and not existing:
                db.executescript(ddl)
                return
            expected = sqlite3.connect(":memory:")
            try:
                expected.executescript(ddl)
                layout = _layout(expected)
                if version == 1:
                    db.execute("BEGIN IMMEDIATE")
                    existing = _layout(db)
                    version = db.execute("PRAGMA user_version").fetchone()[0]
                    if version == 1 and existing == {k: v for k, v in layout.items() if k != "report_revisions"}:
                        db.execute(layout["report_revisions"])
                        db.execute("PRAGMA user_version = 2")
                        existing, version = _layout(db), 2
                compatible = (
                    version == expected.execute("PRAGMA user_version").fetchone()[0]
                    and existing == _layout(expected)
                )
            finally:
                expected.close()
            if not compatible:
                raise IncompatibleEvidenceSchema(
                    "Incompatible evidence layout. Preserve this database and use a fresh path."
                )

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        try:
            with db:
                yield db
                if db.in_transaction and self.before_commit:
                    self.before_commit()
        finally:
            db.close()

    def start(self, run_id: str, manifest: dict):
        with self.connect() as db:
            db.execute(
                "INSERT INTO runs(run_id,created_utc,manifest_json) VALUES (?,?,?)",
                (run_id, utc_now(), serialize(manifest)),
            )

    def manifest(self, run_id: str) -> dict:
        with self.connect() as db:
            row = db.execute("SELECT manifest_json FROM runs WHERE run_id=?", (run_id,)).fetchone()
            if row is None:
                raise KeyError(run_id)
            try:
                manifest = json.loads(row[0])
            except (ValueError, TypeError):
                raise InvalidSavedBrief("invalid_saved_brief") from None
            if not isinstance(manifest, dict):
                raise InvalidSavedBrief("invalid_saved_brief")
            return manifest

    def upgrade_pending_manifest(self, run_id: str, original: dict, upgraded: dict) -> None:
        with self.connect() as db:
            changed = db.execute(
                "UPDATE runs SET manifest_json=? WHERE run_id=? AND manifest_json=? AND as_of_utc IS NULL",
                (serialize(upgraded), run_id, serialize(original)),
            )
            if not changed.rowcount:
                raise RuntimeError("The run changed before its pre-search upgrade.")

    def has_run(self, run_id: str) -> bool:
        with self.connect() as db:
            return db.execute("SELECT 1 FROM runs WHERE run_id=?", (run_id,)).fetchone() is not None

    def freeze_cutoff(self, run_id: str, *, approved_plan: dict | None = None) -> str:
        with self.connect() as db:
            db.execute(
                "UPDATE runs SET as_of_utc=COALESCE(as_of_utc,?) WHERE run_id=?", (utc_now(), run_id)
            )
            cutoff, raw = db.execute(
                "SELECT as_of_utc,manifest_json FROM runs WHERE run_id=?", (run_id,)
            ).fetchone()
            if approved_plan is not None:
                manifest = json.loads(raw)
                if "approved_plan" in manifest and manifest["approved_plan"] != approved_plan:
                    raise RuntimeError("The approved search plan has changed.")
                manifest.update(as_of_utc=cutoff, approved_plan=approved_plan)
                manifest.setdefault("attempted_variants", [])
                manifest.setdefault("executed_variants", [])
                db.execute("UPDATE runs SET manifest_json=? WHERE run_id=?", (serialize(manifest), run_id))
            return cutoff

    @staticmethod
    def _record_variant(db, run_id: str, field: str, query: dict) -> None:
        manifest = json.loads(db.execute("SELECT manifest_json FROM runs WHERE run_id=?", (run_id,)).fetchone()[0])
        if "approved_plan" not in manifest:
            return
        if not any(query in variants for variants in manifest["approved_plan"]["rounds"]):
            raise RuntimeError("Query outside the pinned search plan.")
        if query not in manifest[field]:
            manifest[field].append(query)
            db.execute("UPDATE runs SET manifest_json=? WHERE run_id=?", (serialize(manifest), run_id))

    def calls(self, run_id: str, operation: str) -> list[dict]:
        prefix = operation + ":"
        with self.connect() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT * FROM api_calls WHERE run_id=? AND substr(call_key,1,length(?))=? "
                    "ORDER BY call_key", (run_id, prefix, prefix),
                )
            ]

    def begin_call(
        self, run_id: str, call_key: str, service: str, cap: int, *, query: dict | None = None,
    ) -> bool:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            total = db.execute(
                "SELECT count(*) FROM api_calls WHERE run_id=? AND service=?", (run_id, service),
            ).fetchone()[0]
            if total >= cap:
                return False
            reserved = bool(db.execute(
                "INSERT INTO api_calls(run_id,call_key,service,started_utc) "
                "VALUES (?,?,?,?) ON CONFLICT(run_id,call_key) DO NOTHING",
                (run_id, call_key, service, utc_now()),
            ).rowcount)
            if reserved and query is not None:
                self._record_variant(db, run_id, "attempted_variants", query)
            if reserved and self._reserve_outbound is not None and not self._reserve_outbound(service):
                db.rollback()
                return False
            return reserved

    @staticmethod
    def _finish(db, run_id, call_key, outcome, receipt):
        if outcome not in {"ok", "error"}:
            raise ValueError("Invalid call outcome.")
        encoded = serialize(receipt)
        updated = db.execute(
            "UPDATE api_calls SET finished_utc=?,outcome=?,receipt_json=? "
            "WHERE run_id=? AND call_key=? AND finished_utc IS NULL",
            (utc_now(), outcome, encoded, run_id, call_key),
        ).rowcount
        if not updated:
            previous = db.execute(
                "SELECT outcome,receipt_json FROM api_calls WHERE run_id=? AND call_key=?",
                (run_id, call_key),
            ).fetchone()
            if previous is None or tuple(previous) != (outcome, encoded):
                raise RuntimeError("Missing or conflicting API call receipt.")

    def finish_call(self, run_id: str, call_key: str, outcome: str, receipt: dict):
        with self.connect() as db:
            self._finish(db, run_id, call_key, outcome, receipt)

    def page(self, run_id: str, provider: str, query_key: str, page: int) -> dict | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT receipt_json FROM pages WHERE run_id=? AND provider=? AND query_key=? AND page=?",
                (run_id, provider, query_key, page),
            ).fetchone()
            return json.loads(row[0]) if row else None

    def save_page(
        self, run_id: str, provider: str, query_key: str, page: int, call_key: str,
        response: ProviderPage, query: dict,
    ) -> dict:
        member_ids: list[str] = []
        repeats = 0
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute(
                "SELECT receipt_json FROM pages WHERE run_id=? AND provider=? AND query_key=? AND page=?",
                (run_id, provider, query_key, page),
            ).fetchone()
            if previous:
                return json.loads(previous[0])
            attempt = db.execute(
                "SELECT service,finished_utc FROM api_calls WHERE run_id=? AND call_key=?",
                (run_id, call_key),
            ).fetchone()
            if attempt is None or tuple(attempt) != ("jobs", None):
                raise RuntimeError("A new jobs page requires an unfinished provider attempt.")
            conflicts = []
            for posting in response.postings:
                inserted = db.execute(
                    "INSERT INTO postings(run_id,posting_id,provider,source_id,posting_json,"
                    "disposition) VALUES (?,?,?,?,?,'candidate') "
                    "ON CONFLICT(run_id,provider,source_id) DO NOTHING",
                    (run_id, posting.posting_id, provider, posting.source_id, posting.model_dump_json()),
                ).rowcount
                if inserted:
                    member_ids.append(posting.posting_id)
                else:
                    repeats += 1
                    existing = db.execute(
                        "SELECT posting_id,posting_json FROM postings WHERE run_id=? AND provider=? AND source_id=?",
                        (run_id, provider, posting.source_id),
                    ).fetchone()
                    member_ids.append(existing[0])
                    if provider == "Adzuna":
                        prior = Posting.model_validate_json(existing[1])
                        if any(getattr(prior, key) != getattr(posting, key) for key in (
                            "salary_min", "salary_max", "salary_predicted", "salary_period", "salary_currency",
                        )):
                            conflicts.append(posting.model_dump(mode="json"))
            self._record_variant(db, run_id, "executed_variants", query)
            receipt = {
                "query": query, "page": page, "posting_ids": sorted(set(member_ids)),
                "repeated_source_ids": repeats, "invalid_rows": response.invalid_rows,
                "provider_total": response.total, "exhausted": response.exhausted,
                "returned_rows": response.returned_rows, "retrieved_utc": utc_now(),
            }
            if conflicts:
                receipt["pay_revisions"] = conflicts
            db.execute(
                "INSERT INTO pages(run_id,provider,query_key,page,receipt_json) VALUES (?,?,?,?,?)",
                (run_id, provider, query_key, page, serialize(receipt)),
            )
            self._finish(db, run_id, call_key, "ok", {"query_key": query_key, "page": page})
            return receipt

    def pages(self, run_id: str) -> list[dict]:
        with self.connect() as db:
            return [
                json.loads(row[0])
                for row in db.execute(
                    "SELECT receipt_json FROM pages WHERE run_id=? ORDER BY rowid", (run_id,)
                )
            ]

    def postings(self, run_id: str, *, ids: set[str] | None = None) -> list[tuple[Posting, str]]:
        selected = serialize(sorted(ids)) if ids is not None else None
        with self.connect() as db:
            return [
                (Posting.model_validate_json(row[0]), row[1])
                for row in db.execute(
                    "SELECT posting_json,disposition FROM postings WHERE run_id=? "
                    "AND (? IS NULL OR posting_id IN (SELECT value FROM json_each(?))) ORDER BY rowid",
                    (run_id, selected, selected),
                )
            ]

    def dispositions(self, run_id: str) -> dict[str, int]:
        with self.connect() as db:
            result = Counter()
            for row in db.execute(
                "SELECT disposition,analysis_json FROM postings WHERE run_id=?", (run_id,)
            ):
                result[row[0]] += 1
                if row[1] and (reason := json.loads(row[1]).get("reason")):
                    result["reason:" + reason] += 1
            return dict(result)

    def exclude(self, run_id: str, changes: list[tuple[str, str, str]]):
        self.save_analysis(
            run_id, [(posting_id, None, status, reason) for posting_id, status, reason in changes]
        )

    def reconsider_window(self, run_id: str, posting_id: str) -> bool:
        """A wider, approved query may return an ad previously outside the date window."""
        with self.connect() as db:
            return bool(db.execute(
                "UPDATE postings SET disposition='candidate',analysis_json=NULL "
                "WHERE run_id=? AND posting_id=? AND disposition='excluded' AND analysis_json=?",
                (run_id, posting_id, serialize({"result": None, "reason": "outside_window"})),
            ).rowcount)

    def save_analysis(
        self, run_id: str,
        records: list[tuple[str, Extraction | None, str, str | None]],
    ):
        with self.connect() as db:
            for posting_id, result, status, reason in records:
                if result is not None and result.posting_id != posting_id:
                    raise ValueError("Analysis posting ID does not match the evidence row.")
                if status == "accepted" and (result is None or not result.relevant):
                    raise ValueError("Accepted postings require validated relevance evidence.")
                payload = {
                    "result": result.model_dump(mode="json") if result else None,
                    "reason": reason,
                }
                updated = db.execute(
                    "UPDATE postings SET disposition=?,analysis_json=? "
                    "WHERE run_id=? AND posting_id=? AND disposition='candidate'",
                    (status, serialize(payload), run_id, posting_id),
                ).rowcount
                if not updated:
                    previous = db.execute(
                        "SELECT disposition,analysis_json FROM postings WHERE run_id=? AND posting_id=?",
                        (run_id, posting_id),
                    ).fetchone()
                    if previous is None or tuple(previous) != (status, serialize(payload)):
                        raise RuntimeError("Missing or conflicting posting analysis.")

    @staticmethod
    def _revision(db, run_id: str, number: int | None):
        if number == 0:
            return None
        row = db.execute(
            "SELECT * FROM report_revisions WHERE run_id=? AND (? IS NULL OR number=?) "
            "ORDER BY number DESC LIMIT 1", (run_id, number, number),
        ).fetchone()
        if row is None and number is not None:
            raise InvalidSavedBrief("revision_not_available")
        return row

    def accepted(self, run_id: str, *, revision: int | None = None) -> list[tuple[Posting, Extraction]]:
        with self.connect() as db:
            saved = self._revision(db, run_id, revision)
            rows = db.execute(
                "SELECT posting_json,analysis_json FROM postings "
                "WHERE run_id=? AND disposition='accepted' ORDER BY posting_id", (run_id,)
            ).fetchall()
        reviews = json.loads(saved["reviews_json"]) if saved else {}
        result = []
        for row in rows:
            posting = Posting.model_validate_json(row[0])
            record = reviews.pop(posting.posting_id, None) if saved else json.loads(row[1])["result"]
            if not record or record.get("posting_id") != posting.posting_id:
                raise InvalidSavedBrief("invalid_saved_brief")
            result.append((posting, Extraction.model_validate(record)))
        if reviews:
            raise InvalidSavedBrief("invalid_saved_brief")
        return result

    def append_revision(self, brief: MarketBrief, rows: list[tuple[Posting, Extraction]]) -> None:
        stamp = brief.run_notes.revision
        if not stamp or stamp.run_id != brief.run_id or stamp.parent + 1 != stamp.number:
            raise InvalidSavedBrief("invalid_saved_brief")
        reviews = {p.posting_id: review.model_dump(mode="json") for p, review in rows}
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = self._revision(db, brief.run_id, None)
            if (latest["number"] if latest else 0) != stamp.parent:
                raise InvalidSavedBrief("revision_conflict")
            inserted = db.execute(
                "INSERT INTO report_revisions(run_id,number,brief_json,reviews_json) "
                "SELECT run_id,?,?,? FROM runs WHERE run_id=? AND brief_json IS NOT NULL "
                "AND json_type(manifest_json,'$.revoked_utc') IS NULL",
                (stamp.number, brief.model_dump_json(), serialize(reviews), brief.run_id),
            )
            if not inserted.rowcount:
                raise InvalidSavedBrief("brief_not_available")

    def reviewed_count(self, run_id: str) -> int:
        with self.connect() as db:
            return sum(
                isinstance(json.loads(row[0]).get("result"), dict)
                for row in db.execute(
                    "SELECT analysis_json FROM postings WHERE run_id=? AND analysis_json IS NOT NULL",
                    (run_id,),
                )
            )

    def usage(self, run_id: str) -> dict[str, int]:
        with self.connect() as db:
            jobs, model, unfinished = db.execute(
                "SELECT coalesce(sum(service='jobs'),0),coalesce(sum(service='model'),0),"
                "coalesce(sum(finished_utc IS NULL),0) FROM api_calls WHERE run_id=?", (run_id,)
            ).fetchone()
        return {"jobs_calls": jobs, "model_calls": model, "unfinished_calls": unfinished}

    def save_brief(self, brief: MarketBrief):
        with self.connect() as db:
            db.execute(
                "UPDATE runs SET brief_json=? WHERE run_id=? AND brief_json IS NULL",
                (brief.model_dump_json(), brief.run_id),
            )

    def revoke_report(self, run_id: str) -> bool:
        """Tombstone a saved report without changing evidence, calls or checkpoints."""
        with self.connect() as db:
            return bool(db.execute(
                "UPDATE runs SET manifest_json=json_set(manifest_json, '$.revoked_utc', ?) "
                "WHERE run_id=? AND brief_json IS NOT NULL AND json_type(manifest_json,'$.revoked_utc') IS NULL",
                (utc_now(), run_id),
            ).rowcount)

    def brief(self, run_id: str, *, revision: int | None = None) -> MarketBrief | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT brief_json FROM runs WHERE run_id=? AND CASE WHEN json_valid(manifest_json) "
                "THEN json_type(manifest_json,'$.revoked_utc') IS NULL END", (run_id,),
            ).fetchone()
            if row is None or row[0] is None:
                return None
            saved = self._revision(db, run_id, revision)
        try:
            brief = MarketBrief.model_validate_json(saved["brief_json"] if saved else row[0])
        except ValidationError:
            raise InvalidSavedBrief("invalid_saved_brief") from None
        stamp = brief.run_notes.revision
        if (brief.run_id != run_id or bool(saved) != bool(stamp)
                or (stamp and (stamp.run_id != run_id or stamp.number != saved["number"]
                               or stamp.parent != stamp.number - 1))):
            raise InvalidSavedBrief("invalid_saved_brief")
        return brief
