"""Account-private watch references and opt-in local fixture scheduling."""

import logging
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta, timezone
from threading import Event, Thread
from typing import Literal
from uuid import UUID, uuid4, uuid5

from pydantic import Field, StrictBool

from .adzuna import CURRENCIES
from .contracts import Contract
from .evidence import fingerprint
from .grounding import parse_date
from .policy import ReportUnavailable, check_report
from .render import publish_brief, read_report
from .run_journal import RunAction, Source
from .search import propose_search
from .service import ServiceError
from .shared import SharedError
from .trends import Capture, capture, signature, strategy, timeline

_SCHEMA = """
CREATE TABLE IF NOT EXISTS watches(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, source TEXT NOT NULL, signature TEXT NOT NULL,
 paused INTEGER DEFAULT 0, muted INTEGER DEFAULT 0, threshold INTEGER, revision INTEGER DEFAULT 1,
 next_slot TEXT, zone TEXT, expires TEXT, remaining INTEGER DEFAULT 0, note TEXT,
 UNIQUE(owner,source,signature));
CREATE TABLE IF NOT EXISTS captures(
 watch TEXT REFERENCES watches(id) ON DELETE CASCADE, run TEXT NOT NULL,
 at TEXT NOT NULL, digest TEXT, slot TEXT, PRIMARY KEY(watch,run), UNIQUE(watch,slot));
CREATE TABLE IF NOT EXISTS alert_reviews(
 watch TEXT REFERENCES watches(id) ON DELETE CASCADE, token TEXT, PRIMARY KEY(watch,token));
"""
ZONES = {"UTC": UTC, "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30))}
WEEK = timedelta(days=7)
GRACE = timedelta(minutes=15)


class AddCapture(Contract):
    source: Source
    run_id: UUID


class Controls(Contract):
    muted: StrictBool
    paused: StrictBool
    threshold: int | None = Field(strict=True, ge=5, le=100)


class Schedule(Contract):
    zone: Literal["UTC", "Asia/Kolkata"]
    first: str = Field(pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d$")
    weeks: int = Field(strict=True, ge=1, le=12)
    consent: StrictBool


class Review(Contract):
    token: str = Field(pattern="^[0-9a-f]{64}$")


class Watches:
    def __init__(self, web, accounts=None):
        self.web, self.accounts = web, accounts
        self.connect = web.journal.connect
        with self.connect() as db:
            db.executescript(_SCHEMA)

    @staticmethod
    def _get(db, owner, ident):
        row = db.execute("SELECT * FROM watches WHERE id=? AND owner=?", (str(ident), owner)).fetchone()
        if not row:
            raise SharedError("watch_not_found", 404)
        return row

    def _load(self, owner, source, run):
        if self.accounts and self.accounts.owner_of(source, run) != owner:
            raise SharedError("run_not_found", 404)
        store = self.web.store(source)
        report = read_report(store, run, "compare", source=source)
        manifest = store.manifest(run)
        policy = check_report(report, "evidence", source=source, manifest=manifest)
        policy.require("store")
        if report.run_id != run or not parse_date(report.run_notes.as_of_utc):
            raise ReportUnavailable("invalid_saved_brief")
        try:
            plan = strategy(report, manifest)
        except (KeyError, TypeError, ValueError):
            raise ReportUnavailable("invalid_search_plan") from None
        return report, plan, signature(report, manifest, plan), manifest, policy

    def add(self, owner, body):
        run = str(body.run_id)
        report, _, sig, _, _ = self._load(owner, body.source, run)
        at = report.run_notes.as_of_utc
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT INTO watches(id,owner,source,signature) VALUES(?,?,?,?) "
                       "ON CONFLICT(owner,source,signature) DO NOTHING",
                       (str(uuid4()), owner, body.source, sig))
            row = db.execute("SELECT * FROM watches WHERE owner=? AND source=? AND signature=?",
                             (owner, body.source, sig)).fetchone()
            if row["paused"]:
                raise SharedError("watch_paused", 409)
            db.execute("INSERT INTO captures(watch,run,at,digest) VALUES(?,?,?,?) "
                       "ON CONFLICT(watch,run) DO NOTHING", (row["id"], run, at, fingerprint(report.model_dump())))
            return {"id": row["id"]}

    def _anchor(self, row):
        with self.connect() as db:
            refs = db.execute("SELECT run,digest FROM captures WHERE watch=? AND digest IS NOT NULL "
                              "ORDER BY at DESC", (row["id"],)).fetchall()
        for ref in refs:
            try:
                report, plan, sig, _, policy = self._load(row["owner"], row["source"], ref["run"])
                if sig == row["signature"] and ref["digest"] == fingerprint(report.model_dump()):
                    return report, plan, policy
            except (ValueError, KeyError):
                continue
        raise SharedError("watch_not_found", 404)

    def _eligible(self, row, plan, policy):
        if self.accounts or row["owner"] != "@local" or row["source"] != "fixture":
            return False
        config = self.web.service("fixture")._configuration
        return (policy.permits("schedule_fixture") and config["provider"] == "FixtureJobs"
                and plan == propose_search(plan.scope, config["limits"]["target"]))

    def summary(self, row):
        report, plan, policy = self._anchor(row)
        scope = report.scope
        return {**{k: row[k] for k in ("id", "source", "threshold", "next_slot", "zone", "expires",
                                       "remaining", "note")},
                "paused": bool(row["paused"]), "muted": bool(row["muted"]),
                "signature": row["signature"][:10], "scope": scope.model_dump(),
                "currency": scope.currency or CURRENCIES.get(scope.country),
                "provider": report.run_notes.provider, "version": report.run_notes.versions.formula,
                "windows": sorted({q.days for group in plan.rounds for q in group}),
                "can_schedule": self._eligible(row, plan, policy)}

    def listing(self, owner):
        with self.connect() as db:
            rows = db.execute("SELECT * FROM watches WHERE owner=? ORDER BY rowid DESC", (owner,)).fetchall()
        results = []
        for row in rows:
            try:
                results.append(self.summary(row))
            except SharedError:
                continue
        return results

    def _point(self, row, ref):
        source, run = row["source"], ref["run"]
        when = datetime.fromisoformat(ref["at"])
        if not ref["digest"]:
            job = self.web.journal.row((source, run))
            if not job or job["state"] not in ("partial", "complete"):
                return Capture(when, None, "Scheduled search: " + (job["state"] if job else "unavailable"))
        try:
            report, plan, sig, manifest, _ = self._load(row["owner"], source, run)
            if sig != row["signature"] or (ref["digest"] and ref["digest"] != fingerprint(report.model_dump())):
                return Capture(when, None, "Definition or evidence changed")
            published = publish_brief(report, manifest=manifest)
            return capture(published, plan, self.web.store(source).accepted(run))
        except (ValueError, KeyError):
            return Capture(when, None, "Evidence unavailable")

    def detail(self, owner, ident):
        with self.connect() as db:
            row = self._get(db, owner, ident)
            refs = db.execute("SELECT * FROM captures WHERE watch=?", (row["id"],)).fetchall()
            read = {r[0] for r in db.execute("SELECT token FROM alert_reviews WHERE watch=?", (row["id"],))}
        summary = self.summary(row)
        samples = [self._point(row, ref) for ref in refs]
        result = timeline(samples, row["threshold"], datetime.now(UTC))
        if row["paused"] or row["muted"]:
            result["alerts"] = []
        for alert in result["alerts"]:
            version = row["revision"] if alert["rule"] in {"pay", "skills"} else 1
            key = fingerprint([row["id"], version, alert["rule"], alert["run"]])
            alert.update(token=key, reviewed=key in read)
        return {**summary, **result}

    def update(self, owner, ident, body):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._get(db, owner, ident)
            db.execute("UPDATE watches SET muted=?,paused=?,threshold=?,revision=revision+? WHERE id=?",
                       (body.muted, body.paused, body.threshold, int(row["threshold"] != body.threshold), row["id"]))
            if body.paused:
                self._stop(db, row, "Paused. Set a new schedule after resuming.")

    def review(self, owner, ident, token):
        if not any(item["token"] == token for item in self.detail(owner, ident)["alerts"]):
            raise SharedError("alert_not_found", 404)
        with self.connect() as db:
            self._get(db, owner, ident)
            db.execute("INSERT OR IGNORE INTO alert_reviews VALUES (?,?)", (str(ident), token))

    @staticmethod
    def _stop(db, row, message):
        db.execute("UPDATE watches SET next_slot=NULL,remaining=0,note=? WHERE id=?",
                   (message, row["id"]))

    def schedule(self, owner, ident, body, now=None):
        now = now or datetime.now(UTC)
        with self.connect() as db:
            row = self._get(db, owner, ident)
        _, plan, policy = self._anchor(row)
        if not body.consent or not self._eligible(row, plan, policy):
            raise SharedError("schedule_denied", 403)
        try:
            first = datetime.fromisoformat(body.first).replace(tzinfo=ZONES[body.zone]).astimezone(UTC)
        except ValueError:
            raise SharedError("invalid_input", 422) from None
        if not now < first <= now + timedelta(days=31):
            raise SharedError("invalid_input", 422)
        expiry = first + WEEK * (body.weeks - 1) + GRACE
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._get(db, owner, ident)
            if row["paused"]:
                raise SharedError("watch_paused", 409)
            if row["next_slot"]:
                raise SharedError("schedule_active", 409)
            db.execute("UPDATE watches SET next_slot=?,zone=?,expires=?,remaining=?,note=NULL WHERE id=?",
                       (first.isoformat(), body.zone, expiry.isoformat(), body.weeks, row["id"]))

    def remove(self, owner, ident, *, schedule_only=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = self._get(db, owner, ident)
            if schedule_only:
                self._stop(db, row, "Schedule stopped.")
            else:
                db.execute("DELETE FROM watches WHERE id=?", (row["id"],))

    def tick(self, now):
        if self.accounts:
            return
        with self.connect() as db:
            rows = db.execute("SELECT * FROM watches WHERE next_slot<=? AND paused=0 AND source='fixture' "
                              "AND owner='@local' AND remaining>0", (now.isoformat(),)).fetchall()
        for row in rows:
            try:
                self._dispatch(row, now)
            except (SharedError, ReportUnavailable, ServiceError):
                with self.connect() as db:
                    db.execute("UPDATE watches SET next_slot=NULL,remaining=0,note=? WHERE id=? AND next_slot=?",
                               ("Schedule stopped. Check permissions, scope and queue capacity.",
                                row["id"], row["next_slot"]))

    def _dispatch(self, row, now):
        report, plan, policy = self._anchor(row)
        if not self._eligible(row, plan, policy):
            raise SharedError("schedule_denied", 403)
        service = self.web.service("fixture")
        service._same_configuration(service.store.manifest(report.run_id))
        slot = datetime.fromisoformat(row["next_slot"])
        remaining = row["remaining"]
        while remaining and now >= slot + GRACE:
            remaining -= 1
            slot += WEEK
        if not remaining or slot > now:
            with self.connect() as db:
                db.execute("UPDATE watches SET remaining=?,next_slot=?,note=? WHERE id=? AND next_slot=?",
                           (remaining, slot.isoformat() if remaining else None,
                            "Missed slots skipped. No catch-up searches.", row["id"], row["next_slot"]))
            return
        run = str(uuid5(UUID(row["id"]), slot.isoformat()))

        def admit(db):
            current = self._get(db, "@local", row["id"])
            if current["paused"] or current["next_slot"] != row["next_slot"] or current["remaining"] != row["remaining"]:
                raise SharedError("schedule_changed", 409)
            db.execute("INSERT INTO captures(watch,run,at,slot) VALUES(?,?,?,?)",
                       (row["id"], run, slot.isoformat(), slot.isoformat()))
            db.execute("UPDATE watches SET remaining=?,next_slot=?,note=? WHERE id=?",
                       (remaining - 1, (slot + WEEK).isoformat() if remaining > 1 else None,
                        None if remaining > 1 else "Schedule finished.", row["id"]))

        action = RunAction("start", {"request": f"{report.scope.role}, {report.scope.location}",
                                     "batch_plan": plan.model_dump(mode="json")})
        self.web.submit(("fixture", run), action, admit=admit)

    @contextmanager
    def scheduler(self):
        if self.accounts:
            yield
            return
        stop = Event()

        def loop():
            while not stop.is_set():
                try:
                    self.tick(datetime.now(UTC))
                except sqlite3.Error:
                    logging.getLogger(__name__).warning("Watch scheduler storage unavailable")
                stop.wait(30)

        worker = Thread(target=loop, daemon=True, name="fixture-watches")
        worker.start()
        try:
            yield
        finally:
            stop.set()
            worker.join()
