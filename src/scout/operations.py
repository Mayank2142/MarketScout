"""Workspace readiness and aggregate-only operator telemetry."""
import os
import shutil
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from threading import Lock
from time import time


def profile(shared):
    default = "development" if not shared else "live" if shared.allow_live else "shared"
    mode = os.getenv("SCOUT_PROFILE", default)
    if mode in {"reviewer", "staging"}:
        if not shared or shared.allow_live or os.getenv("PYTHON_DOTENV_DISABLED") != "1" or any(
            os.getenv(k) for k in ("GEMINI_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY", "OPENAI_API_KEY")
        ):
            raise ValueError("Review and staging require HTTPS accounts, disabled dotenv and no provider access.")
    elif mode != default:
        raise ValueError("Workspace profile does not match the configured origin and provider policy.")
    return mode


def ready(web):
    try:
        if web._closing.is_set() or shutil.disk_usage(web.directory).free < 16 * 1024 * 1024:
            return False
        for path, table in ((web.journal.path, "dispatch"), (web.directory / "projects.db", "projects")):
            if not path.is_file():
                return False
            with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=.5)) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("SELECT 1 FROM " + table + " LIMIT 1")
                db.rollback()
        return True
    except (sqlite3.Error, OSError, ValueError):
        return False


class Monitor:
    def __init__(self):
        self.lock = Lock()
        self.counters = Counter(requests=0, server_errors=0, rejected=0, invalid_citations=0)

    def record(self, status):
        with self.lock:
            self.counters["requests"] += 1
            self.counters["server_errors"] += int(status >= 500)
            self.counters["rejected"] += int(status == 429)

    def citation_error(self):
        with self.lock:
            self.counters["invalid_citations"] += 1

    def report(self, web):
        with self.lock:
            stats = dict(self.counters)
        stats["server_error_rate"] = stats["server_errors"] / max(1, stats["requests"])
        with web.journal.connect() as db:
            row = db.execute(
                "SELECT count(*),min(enqueued) FROM dispatch WHERE state='queued'"
            ).fetchone()
            attempts = dict(db.execute(
                "SELECT service, used FROM workspace_provider_usage WHERE day=?",
                (datetime.now(UTC).date().isoformat(),)
            )) if web.journal.shared else None
            states = dict(db.execute("SELECT state,count(*) FROM dispatch GROUP BY state"))
            calls = db.execute("SELECT coalesce(sum(jobs),0),coalesce(sum(model),0) FROM dispatch").fetchone()
        return {"http_since_restart": stats, "states": states, "queued": row[0],
                "oldest_queued_seconds": max(0, int(time() - row[1])) if row[0] else 0,
                "workspace_calls_today_utc": attempts, "journal_attempts": {"jobs": calls[0], "model": calls[1]},
                "free_bytes": shutil.disk_usage(web.directory).free, "ready": ready(web),
                "index_mode": "on_demand", "index_backlog": 0, "provider_work_disabled": web.journal.killed()}
