"""Optional shared workspace with revocable access keys and durable admissions."""

import argparse
import hashlib
import os
import re
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import time
from urllib.parse import urlsplit

SESSION_COOKIE = "__Host-scout_session"
SESSION_SECONDS = 12 * 60 * 60
_SECRET = re.compile(r"[A-Za-z0-9_-]{43}")
_ACCOUNT = re.compile(r"[a-z][a-z0-9_-]{2,39}")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    name TEXT PRIMARY KEY,
    access_digest TEXT NOT NULL UNIQUE,
    enabled INTEGER NOT NULL CHECK (enabled IN (0,1))
);
CREATE TABLE IF NOT EXISTS google_proofs (
    digest TEXT PRIMARY KEY,
    expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS google_members (
    account TEXT PRIMARY KEY REFERENCES accounts(name)
);
CREATE TABLE IF NOT EXISTS sessions (
    digest TEXT PRIMARY KEY,
    account TEXT NOT NULL REFERENCES accounts(name),
    expires INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_by_account ON sessions(account);
CREATE TABLE IF NOT EXISTS owned_runs (
    source TEXT NOT NULL CHECK (source IN ('fixture','live')),
    run_id TEXT NOT NULL,
    account TEXT NOT NULL REFERENCES accounts(name),
    request_digest TEXT NOT NULL,
    PRIMARY KEY (source, run_id)
);
CREATE INDEX IF NOT EXISTS runs_by_account ON owned_runs(account,source);
CREATE TABLE IF NOT EXISTS daily_usage (
    day TEXT NOT NULL,
    account TEXT NOT NULL REFERENCES accounts(name),
    category TEXT NOT NULL,
    used INTEGER NOT NULL CHECK (used > 0),
    PRIMARY KEY (day,account,category)
);
CREATE TABLE IF NOT EXISTS workspace_provider_usage (
    day TEXT NOT NULL,
    service TEXT NOT NULL CHECK (service IN ('jobs','model')),
    used INTEGER NOT NULL CHECK (used > 0),
    PRIMARY KEY (day,service)
);
"""


class SharedError(ValueError):
    def __init__(self, code: str, status: int):
        super().__init__(code)
        self.status = status


@dataclass(frozen=True)
class SharedConfig:
    origin: str
    allow_live: bool = False
    runs_per_day: int = 20
    live_runs_per_day: int = 4
    ai_questions_per_day: int = 10
    jobs_calls_per_day: int = 50
    model_calls_per_day: int = 120
    sharing: bool = False

    def __post_init__(self):
        url = urlsplit(self.origin)
        if (url.scheme != "https" or not url.hostname or url.username is not None
                or url.hostname != url.hostname.strip() or self.origin != f"https://{url.netloc}"
                or not self.origin.isascii()):
            raise ValueError("Use an exact HTTPS origin for SCOUT_SHARED_ORIGIN.")
        # Accessing port also validates its format and range.
        if url.port == 0 or min(
            self.runs_per_day, self.live_runs_per_day, self.ai_questions_per_day,
            self.jobs_calls_per_day, self.model_calls_per_day,
        ) < 1:
            raise ValueError("Shared ports and allowances must be positive.")

    @property
    def hostname(self) -> str:
        return urlsplit(self.origin).hostname or ""

    @classmethod
    def from_env(cls):
        origin = os.environ.get("SCOUT_SHARED_ORIGIN", "").strip()
        if not origin:
            return None
        return cls(
            origin=origin, allow_live=os.environ.get("SCOUT_SHARED_LIVE") == "1",
            runs_per_day=int(os.environ.get("SCOUT_SHARED_RUNS_PER_DAY", "20")),
            live_runs_per_day=int(os.environ.get("SCOUT_SHARED_LIVE_RUNS_PER_DAY", "4")),
            ai_questions_per_day=int(os.environ.get("SCOUT_SHARED_AI_PER_DAY", "10")),
            jobs_calls_per_day=int(os.environ.get("SCOUT_SHARED_JOBS_CALLS_PER_DAY", "50")),
            model_calls_per_day=int(os.environ.get("SCOUT_SHARED_MODEL_CALLS_PER_DAY", "120")),
            sharing=os.environ.get("SCOUT_ENABLE_SHARING") == "1",
        )


@contextmanager
def single_web_worker(directory: Path):
    """Hold an OS file lock for the lifespan of the HTTP graph worker."""
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / "worker.lock").open("a+b") as lease:
        if lease.tell() == 0:
            lease.write(b"\0")
            lease.flush()
        lease.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lease.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RuntimeError("A Market Scout web worker already owns this data directory.") from None
        # Closing the descriptor releases the lock, including after process failure.
        yield


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class Accounts:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(_SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def issue_key(self, name: str, *, rotate: bool = False) -> str:
        if not _ACCOUNT.fullmatch(name):
            raise ValueError("Use an account name of 3–40 lowercase letters, digits, underscores or hyphens.")
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if rotate:
                if not db.execute("UPDATE accounts SET access_digest=?,enabled=1 WHERE name=?",
                                  (_digest(token), name)).rowcount:
                    raise ValueError("Unknown account.")
                db.execute("DELETE FROM sessions WHERE account=?", (name,))
            else:
                if not db.execute(
                    "INSERT INTO accounts VALUES (?,?,1) ON CONFLICT(name) DO NOTHING",
                    (name, _digest(token)),
                ).rowcount:
                    raise ValueError("This account already exists. Rotate its access key to replace it.")
        return token

    def revoke_account(self, name: str) -> None:
        with self.connect() as db:
            if not db.execute("UPDATE accounts SET enabled=0 WHERE name=?", (name,)).rowcount:
                raise ValueError("Unknown account.")
            db.execute("DELETE FROM sessions WHERE account=?", (name,))

    def sign_in(self, key: str, current_token: str | None) -> tuple[str, str]:
        if not _SECRET.fullmatch(key):
            raise SharedError("invalid_access_key", 401)
        with self.connect() as db:
            # Verify the key again under the write lock before registering the session.
            if not db.execute(
                "SELECT 1 FROM accounts WHERE access_digest=? AND enabled=1", (_digest(key),),
            ).fetchone():
                raise SharedError("invalid_access_key", 401)
            db.execute("BEGIN IMMEDIATE")
            account = db.execute(
                "SELECT name FROM accounts WHERE access_digest=? AND enabled=1", (_digest(key),),
            ).fetchone()
            if not account:
                raise SharedError("invalid_access_key", 401)
            return self._session(db, account[0], current_token)

    def google_session(
        self, name: str, proof: str, expires: int, current_token: str | None,
    ) -> tuple[str, str]:
        if not re.fullmatch(r"g_[a-f0-9]{32}", name) or name == os.getenv("SCOUT_OPERATOR"):
            raise SharedError("google_not_invited", 403)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time())
            db.execute("DELETE FROM google_proofs WHERE expires<=?", (now,))
            if expires <= now or not db.execute(
                "INSERT INTO google_proofs VALUES (?,?) ON CONFLICT DO NOTHING", (proof, expires),
            ).rowcount:
                raise SharedError("invalid_google_signin", 401)
            if db.execute(
                "INSERT INTO accounts VALUES (?,?,1) ON CONFLICT(name) DO NOTHING",
                (name, _digest(secrets.token_urlsafe(32))),
            ).rowcount:
                db.execute("INSERT INTO google_members VALUES (?)", (name,))
            if not db.execute(
                "SELECT 1 FROM google_members m JOIN accounts a ON m.account=a.name "
                "WHERE a.enabled=1 AND a.name=?", (name,),
            ).fetchone():
                raise SharedError("google_not_invited", 403)
            return self._session(db, name, current_token)

    @staticmethod
    def _session(db: sqlite3.Connection, name: str, current_token: str | None) -> tuple[str, str]:
        now = int(time())
        db.execute("DELETE FROM sessions WHERE expires <= ?", (now,))
        if current_token and _SECRET.fullmatch(current_token):
            db.execute("DELETE FROM sessions WHERE digest=?", (_digest(current_token),))
        token = secrets.token_urlsafe(32)
        db.execute("INSERT INTO sessions VALUES (?,?,?)",
                   (_digest(token), name, now + SESSION_SECONDS))
        return name, token

    def sign_out(self, token: str | None) -> None:
        if token and _SECRET.fullmatch(token):
            with self.connect() as db:
                db.execute("DELETE FROM sessions WHERE digest=?", (_digest(token),))

    def user_for(self, token: str | None) -> str | None:
        if not token or not _SECRET.fullmatch(token):
            return None
        with self.connect() as db:
            row = db.execute(
                "SELECT s.account FROM sessions s JOIN accounts a ON a.name=s.account "
                "WHERE s.digest=? AND s.expires>? AND a.enabled=1",
                (_digest(token), int(time())),
            ).fetchone()
            return row[0] if row else None

    def owner_of(self, source: str, run_id: str) -> str | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT account FROM owned_runs WHERE source=? AND run_id=?", (source, run_id),
            ).fetchone()
            return row[0] if row else None

    def run_ids(self, name: str, source: str) -> list[str]:
        with self.connect() as db:
            return [row[0] for row in db.execute(
                "SELECT run_id FROM owned_runs WHERE account=? AND source=?", (name, source),
            )]

    @staticmethod
    def _charge(db: sqlite3.Connection, name: str, day: str, category: str, cap: int) -> bool:
        return bool(db.execute(
            "INSERT INTO daily_usage VALUES (?,?,?,1) "
            "ON CONFLICT(day,account,category) DO UPDATE SET used=used+1 WHERE used < ?",
            (day, name, category, cap),
        ).rowcount)

    def claim_run(
        self, name: str, source: str, run_id: str, request_digest: str,
        config: SharedConfig, *, evidence_exists: bool,
    ) -> None:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.claim_run_in(db, name, source, run_id, request_digest, config, evidence_exists=evidence_exists)

    def claim_run_in(
        self, db: sqlite3.Connection, name: str, source: str, run_id: str, request_digest: str,
        config: SharedConfig, *, evidence_exists: bool,
    ) -> None:
        """Claim ownership in the same transaction as the HTTP action journal."""
        if not db.execute("SELECT 1 FROM accounts WHERE name=? AND enabled=1", (name,)).fetchone():
            raise SharedError("signin_required", 401)
        existing = db.execute(
            "SELECT account,request_digest FROM owned_runs WHERE source=? AND run_id=?", (source, run_id),
        ).fetchone()
        if existing:
            if existing[0] != name:
                raise SharedError("run_not_found", 404)
            if existing[1] != request_digest:
                raise SharedError("conflicting_request", 409)
            return
        if evidence_exists:
            raise SharedError("run_not_found", 404)
        day = datetime.now(UTC).date().isoformat()
        if not self._charge(db, name, day, "run", config.runs_per_day):
            raise SharedError("daily_run_limit", 429)
        if source == "live" and not self._charge(db, name, day, "live_run", config.live_runs_per_day):
            raise SharedError("daily_live_limit", 429)
        db.execute("INSERT INTO owned_runs VALUES (?,?,?,?)", (source, run_id, name, request_digest))

    @staticmethod
    def _charge_provider(db: sqlite3.Connection, day: str, service: str, cap: int) -> bool:
        return bool(db.execute(
            "INSERT INTO workspace_provider_usage VALUES (?,?,1) "
            "ON CONFLICT(day,service) DO UPDATE SET used=used+1 WHERE used < ?",
            (day, service, cap),
        ).rowcount)

    def reserve_provider_call(self, service: str, config: SharedConfig) -> bool:
        cap = {"jobs": config.jobs_calls_per_day, "model": config.model_calls_per_day}[service]
        with self.connect() as db:
            return self._charge_provider(db, datetime.now(UTC).date().isoformat(), service, cap)

    def reserve_question(self, name: str, cap: int, *, workspace_model_cap: int | None = None) -> bool:
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM accounts WHERE name=? AND enabled=1", (name,)).fetchone():
                return False
            day = datetime.now(UTC).date().isoformat()
            if not self._charge(db, name, day, "ai_question", cap):
                return False
            if workspace_model_cap is not None and not self._charge_provider(db, day, "model", workspace_model_cap):
                db.rollback()
                return False
            return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Manage accounts for the shared Market Scout workspace.")
    parser.add_argument("--data-dir", type=Path, default=Path(os.environ.get("SCOUT_DATA_DIR", "data")))
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--create", metavar="NAME")
    actions.add_argument("--rotate", metavar="NAME")
    actions.add_argument("--revoke", metavar="NAME")
    args = parser.parse_args(argv)
    accounts = Accounts(args.data_dir / "shared" / "accounts.db")
    try:
        if args.revoke:
            accounts.revoke_account(args.revoke)
            print(f"Revoked {args.revoke}.")
        else:
            print(accounts.issue_key(args.create or args.rotate, rotate=args.rotate is not None))
    except ValueError as error:
        parser.exit(2, f"{error}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
