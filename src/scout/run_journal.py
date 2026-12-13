"""Durable, single-host admission and fair dispatch. One pending action per run."""
import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import time
from typing import Literal

from .config import Limits
from .evidence import fingerprint, serialize
from .service import ServiceError
from .shared import Accounts, SharedConfig, SharedError

Source = Literal["fixture", "live"]
Operation = Literal["start", "resume", "cancel", "recover"]
RunKey = tuple[Source, str]
Admission = Callable[[sqlite3.Connection], None]
LEASE = 90
CAPS = {"jobs": Limits().jobs_calls, "model": Limits().model_calls}
ACTIVE = ("queued", "running", "cancelling")


@dataclass(frozen=True)
class RunAction:
    operation: Operation
    payload: dict

    @property
    def digest(self):
        return fingerprint({k: v for k, v in self.payload.items() if k != "preferred_currency"})

    @property
    def token(self):
        kind = "plan" if "plan" in self.payload else self.operation
        return kind + ":" + self.payload.get("interrupt_id", "")


@dataclass(frozen=True)
class Claim:
    key: RunKey
    action: RunAction
    fence: int
    replay: bool


_SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_reviews (
    owner TEXT, source TEXT, run_id TEXT, token TEXT, choice TEXT NOT NULL,
    PRIMARY KEY(owner,source,run_id,token));
CREATE TABLE IF NOT EXISTS pending_actions (
    source TEXT NOT NULL, run_id TEXT NOT NULL, operation TEXT NOT NULL, payload_json TEXT NOT NULL,
    PRIMARY KEY(source,run_id));
CREATE TABLE IF NOT EXISTS dispatch (
    source TEXT NOT NULL, run_id TEXT NOT NULL, owner TEXT NOT NULL, parent TEXT, state TEXT NOT NULL,
    enqueued REAL NOT NULL, available REAL NOT NULL, started REAL, lease REAL, fence INTEGER DEFAULT 0,
    attempts INTEGER DEFAULT 0, error TEXT, finished REAL, uncertain INTEGER DEFAULT 0,
    jobs INTEGER DEFAULT 0, model INTEGER DEFAULT 0, PRIMARY KEY(source,run_id));
CREATE INDEX IF NOT EXISTS dispatch_wait ON dispatch(source,state,available);
CREATE TABLE IF NOT EXISTS operations (
    source TEXT, run_id TEXT, token TEXT, digest TEXT, result TEXT,
    PRIMARY KEY(source,run_id,token));
CREATE TABLE IF NOT EXISTS batches (
    id TEXT PRIMARY KEY, source TEXT, owner TEXT, digest TEXT, preview TEXT, created REAL);
CREATE TABLE IF NOT EXISTS scheduler (
    source TEXT PRIMARY KEY, turn INTEGER DEFAULT 0, streak INTEGER DEFAULT 0,
    failures INTEGER DEFAULT 0, blocked REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS owner_turns (
    source TEXT, owner TEXT, last_turn INTEGER, PRIMARY KEY(source,owner));
"""


class RunJournal:
    def __init__(self, path: Path, shared: SharedConfig | None = None):
        self.path, self.shared = path, shared
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)
            db.execute("BEGIN IMMEDIATE")
            for source in ("fixture", "live"):
                db.execute("INSERT OR IGNORE INTO scheduler(source) VALUES (?)", (source,))
            # Only after acquiring the OS process lock can a successor reclaim abandoned leases.
            db.execute("UPDATE dispatch SET state='queued', lease=NULL, fence=fence+1 WHERE state='running'")
            db.execute("UPDATE dispatch SET state='cancelled', fence=fence+1 WHERE state='cancelling'")
            db.execute("DELETE FROM pending_actions WHERE (source,run_id) IN "
                       "(SELECT source,run_id FROM dispatch WHERE state='cancelled')")
            for source, ident, op, payload in db.execute("SELECT * FROM pending_actions").fetchall():
                key = (source, ident)
                if self.row(key, db):
                    continue
                owner = "@local"
                if shared:
                    row = db.execute("SELECT account FROM owned_runs WHERE source=? AND run_id=?", key).fetchone()
                    if not row:
                        continue
                    owner = row[0]
                self._insert(db, key, RunAction(op, json.loads(payload)), owner, None)
                db.execute("UPDATE dispatch SET attempts=1 WHERE source=? AND run_id=?", key)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def row(self, key, db=None):
        if db is None:
            with self.connect() as conn:
                return self.row(key, conn)
        return db.execute("SELECT * FROM dispatch WHERE source=? AND run_id=?", key).fetchone()

    def pending(self, key: RunKey, db=None) -> RunAction | None:
        if db is None:
            with self.connect() as conn:
                return self.pending(key, conn)
        row = db.execute("SELECT operation,payload_json FROM pending_actions WHERE source=? AND run_id=?", key).fetchone()
        return RunAction(row[0], json.loads(row[1])) if row else None

    def _insert(self, db, key, action, owner, parent):
        now = time()
        db.execute("INSERT OR REPLACE INTO pending_actions VALUES (?,?,?,?)",
                   (*key, action.operation, serialize(action.payload)))
        db.execute("""INSERT INTO dispatch(source,run_id,owner,parent,state,enqueued,available)
                    VALUES(?,?,?,?,'queued',?,?) ON CONFLICT(source,run_id) DO UPDATE SET
                    state='queued',enqueued=excluded.enqueued,available=excluded.available,
                    attempts=0,started=NULL,finished=NULL,error=NULL,lease=NULL""", (*key, owner, parent, now, now))
        if action.operation != "recover":
            db.execute("INSERT OR REPLACE INTO operations VALUES (?,?,?,?,NULL)",
                       (*key, action.token, action.digest))

    def accept(self, items, owner, batch=None):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            source = items[0][0][0]
            if batch:
                old = db.execute("SELECT * FROM batches WHERE id=?", (batch["id"],)).fetchone()
                if old:
                    if old["owner"] != owner:
                        raise SharedError("run_not_found", 404)
                    if old["digest"] != batch["digest"]:
                        raise ServiceError("conflicting_request")
                    return
            retry_key = None
            for key, action, _ in items:
                row = self.row(key, db)
                if row and row["owner"] != owner:
                    raise SharedError("run_not_found", 404)
                if row and batch:
                    raise ServiceError("conflicting_request")
                old = db.execute("SELECT digest FROM operations WHERE source=? AND run_id=? AND token=?",
                                 (*key, action.token)).fetchone()
                if old:
                    if old[0] != action.digest:
                        raise ServiceError("conflicting_request")
                    return
                if row and row["state"] == "cancelled":
                    raise ServiceError("run_cancelled")
                if row and row["uncertain"]:
                    raise ServiceError("uncertain_provider_call")
                if row and row["state"] in ACTIVE:
                    if action.operation == "recover":
                        return
                    raise ServiceError("saved_action_pending")
                if row and row["state"] == "failed" and self.pending(key, db):
                    if action.operation != "recover":
                        raise ServiceError("saved_action_pending")
                    retry_key = key
            waiting, mine = db.execute("SELECT count(*),coalesce(sum(owner=?),0) FROM dispatch WHERE state='queued'",
                                       (owner,)).fetchone()
            if waiting + len(items) > 10 or mine + len(items) > 3:
                raise SharedError("queue_full", 429)
            if db.execute("SELECT blocked FROM scheduler WHERE source=?", (source,)).fetchone()[0] > time():
                raise SharedError("source_cooling_down", 503)
            if retry_key:
                db.execute("UPDATE dispatch SET state='queued',available=?,enqueued=?,error=NULL,finished=NULL "
                           "WHERE source=? AND run_id=?", (time(), time(), *retry_key))
                return
            if batch:
                db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?)",
                           (batch["id"], source, owner, batch["digest"], serialize(batch), time()))
            for key, action, admit in items:
                if admit:
                    admit(db)
                self._insert(db, key, action, owner, batch["id"] if batch else None)

    def claim(self, source):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            schedule = db.execute("SELECT * FROM scheduler WHERE source=?", (source,)).fetchone()
            now = time()
            if schedule["blocked"] > now:
                return None
            row = db.execute("""
                SELECT d.*,p.operation,p.payload_json FROM dispatch d JOIN pending_actions p USING(source,run_id)
                LEFT JOIN owner_turns t USING(source,owner)
                WHERE d.source=? AND d.state='queued' AND d.available<=?
                ORDER BY (p.operation='start')=?, coalesce(t.last_turn,0), d.enqueued, d.rowid LIMIT 1
            """, (source, now, int(schedule["streak"] < 2))).fetchone()
            if not row:
                return None
            key = source, row["run_id"]
            db.execute("UPDATE dispatch SET state='running',lease=?,started=?,fence=fence+1,attempts=attempts+1 "
                       "WHERE source=? AND run_id=?", (now+LEASE, now, *key))
            db.execute("INSERT OR REPLACE INTO owner_turns VALUES (?,?,?)",
                       (source, row["owner"], schedule["turn"]+1))
            db.execute("UPDATE scheduler SET turn=turn+1,streak=? WHERE source=?",
                       (0 if row["operation"] == "start" else schedule["streak"]+1, source))
            return Claim(key, RunAction(row["operation"], json.loads(row["payload_json"])),
                         row["fence"]+1, row["attempts"] > 0)

    def guard(self, claim, db=None, *, settling=False):
        row = self.row(claim.key, db)
        if (not row or row["fence"] != claim.fence or row["state"] not in ("running", "cancelling")
                or row["lease"] <= time()):
            raise ServiceError("lease_lost")
        if not settling:
            if row["state"] == "cancelling":
                raise ServiceError("run_cancelled")
            if claim.key[0] == "live" and self.killed():
                raise ServiceError("live_disabled")
        return row

    def park_expired(self, claim):
        with self.connect() as db:
            db.execute("UPDATE dispatch SET state='failed',error='storage_unavailable',lease=NULL "
                       "WHERE source=? AND run_id=? AND fence=? AND state IN ('running','cancelling')",
                       (*claim.key, claim.fence))

    def killed(self):
        import os
        return bool((self.shared and not self.shared.allow_live) or os.getenv("SCOUT_DISABLE_LIVE") == "1"
                    or (self.path.parent / "STOP_LIVE").exists())

    def renew(self, claim):
        with self.connect() as db:
            db.execute("UPDATE dispatch SET lease=? WHERE source=? AND run_id=? AND fence=? "
                       "AND state IN ('running','cancelling') AND lease>?", (time()+LEASE, *claim.key, claim.fence, time()))

    def reserve(self, claim, service):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.guard(claim, db)
            cap = CAPS[service]
            if row["parent"]:
                count = db.execute("SELECT count(*) FROM dispatch WHERE parent=?", (row["parent"],)).fetchone()[0]
                cap //= count
            if row[service] >= cap:
                return False
            if self.shared and claim.key[0] == "live":
                maximum = {"jobs": self.shared.jobs_calls_per_day, "model": self.shared.model_calls_per_day}
                if not db.execute("SELECT 1 FROM accounts WHERE name=? AND enabled=1", (row["owner"],)).fetchone():
                    raise ServiceError("account_disabled")
                if not Accounts._charge_provider(db, datetime.now(UTC).date().isoformat(), service, maximum[service]):
                    return False
            db.execute(f"UPDATE dispatch SET {service}={service}+1 WHERE source=? AND run_id=?", claim.key)
            return True

    def stop(self, key):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.row(key, db)
            if not row:
                raise SharedError("run_not_found", 404)
            if row["state"] in ("cancelled", "cancelling"):
                return
            if row["state"] == "queued":
                db.execute("UPDATE dispatch SET state='cancelled',finished=? WHERE source=? AND run_id=?", (time(), *key))
                db.execute("DELETE FROM pending_actions WHERE source=? AND run_id=?", key)
                db.execute("UPDATE operations SET result='cancelled' WHERE source=? AND run_id=? AND result IS NULL", key)
            elif row["state"] == "running":
                db.execute("UPDATE dispatch SET state='cancelling' WHERE source=? AND run_id=?", key)
            else:
                raise ServiceError("action_settled")

    def finish(self, claim, state, code, uncertain=0, parked=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self.guard(claim, db, settling=True)
            if row["state"] == "cancelling" and state not in ("complete", "partial"):
                state, code, parked = "cancelled", None, False
            db.execute("UPDATE dispatch SET state=?,error=?,finished=?,uncertain=?,lease=NULL "
                       "WHERE source=? AND run_id=?", (state, code, time(), uncertain, *claim.key))
            if not parked:
                db.execute("DELETE FROM pending_actions WHERE source=? AND run_id=?", claim.key)
                if code and claim.action.operation in ("resume", "cancel"):
                    db.execute("DELETE FROM operations WHERE source=? AND run_id=? AND token=?",
                               (*claim.key, claim.action.token))
                else:
                    db.execute("UPDATE operations SET result=? WHERE source=? AND run_id=? AND token=?",
                               (state, *claim.key, claim.action.token))
            if code in ("jobs_unavailable", "jobs_rate_limited", "jobs_timeout", "intake_unavailable",
                        "action_failed", "model_request_failed", "jobs_credentials", "tool_selection_failed"):
                db.execute("UPDATE scheduler SET failures=failures+1,blocked=CASE WHEN failures>=2 THEN ? ELSE 0 END "
                           "WHERE source=?", (time()+30, claim.key[0]))
            elif state in ("complete", "partial", "waiting_input"):
                db.execute("UPDATE scheduler SET failures=0,blocked=0 WHERE source=?", (claim.key[0],))
