"""Persist accepted HTTP actions until the worker settles them."""

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from .evidence import serialize
from .service import ServiceError

Source = Literal["fixture", "live"]
Operation = Literal["start", "resume", "cancel", "recover"]
RunKey = tuple[Source, str]
Admission = Callable[[sqlite3.Connection], None]


@dataclass(frozen=True)
class RunAction:
    operation: Operation
    payload: dict


class RunJournal:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("""
                CREATE TABLE IF NOT EXISTS pending_actions (
                    source TEXT NOT NULL CHECK (source IN ('fixture','live')),
                    run_id TEXT NOT NULL,
                    operation TEXT NOT NULL CHECK (operation IN ('start','resume','cancel','recover')),
                    payload_json TEXT NOT NULL,
                    PRIMARY KEY (source, run_id)
                )
            """)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=5)
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def pending(self, key: RunKey) -> RunAction | None:
        with self.connect() as db:
            row = db.execute(
                "SELECT operation,payload_json FROM pending_actions WHERE source=? AND run_id=?", key,
            ).fetchone()
        return RunAction(row[0], json.loads(row[1])) if row else None

    def accept(self, key: RunKey, action: RunAction, admit: Admission | None) -> None:
        payload = serialize(action.payload)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute(
                "SELECT operation,payload_json FROM pending_actions WHERE source=? AND run_id=?", key,
            ).fetchone()
            if existing is not None and existing != (action.operation, payload):
                raise ServiceError("saved_action_pending")
            if admit is not None:
                admit(db)
            if existing is None:
                db.execute(
                    "INSERT INTO pending_actions VALUES (?,?,?,?)", (*key, action.operation, payload),
                )

    def finish(self, key: RunKey, action: RunAction) -> None:
        with self.connect() as db:
            db.execute(
                "DELETE FROM pending_actions WHERE source=? AND run_id=? AND operation=? AND payload_json=?",
                (*key, action.operation, serialize(action.payload)),
            )
