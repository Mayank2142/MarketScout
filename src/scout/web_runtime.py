"""Bound the HTTP worker and keep SQLite checkpoints authoritative."""

import logging
import sqlite3
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock
from typing import Literal

from pydantic import Field

from .brief_questions import BriefAssistant
from .config import Settings
from .contracts import Contract
from .evidence import EvidenceStore, IncompatibleEvidenceSchema, InvalidSavedBrief
from .runtime import Runtime, open_runtime
from .service import ProgressCallback, RunService, ServiceError
from .state import RunProgress, RunSnapshot

Source = Literal["fixture", "live"]
Operation = Literal["start", "resume", "cancel", "recover"]
RunAction = Callable[[ProgressCallback], RunSnapshot]
RunKey = tuple[Source, str]
STORAGE_ERRORS = (OSError, sqlite3.DatabaseError, IncompatibleEvidenceSchema)
_LOG = logging.getLogger(__name__)


class Activity(Contract):
    active: bool = False
    operation: Operation | None = None
    events: list[RunProgress] = Field(default_factory=list)
    error_code: str | None = None


@dataclass
class Job:
    operation: Operation
    signature: str
    events: deque[RunProgress] = field(default_factory=lambda: deque(maxlen=24))
    active: bool = True
    error_code: str | None = None


class WebRuntime:
    """One local process with one permitted action for each source."""

    def __init__(self, directory: Path):
        self.directory = directory
        self.assistant = BriefAssistant()
        self._runtimes: dict[Source, Runtime] = {}
        self._stores: dict[Source, EvidenceStore] = {}
        self._resources_lock = Lock()
        self._jobs: dict[RunKey, Job] = {}
        self._jobs_lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scout")

    def _directory(self, source: Source) -> Path:
        return self.directory / "search-fixtures" if source == "fixture" else self.directory

    def service(self, source: Source) -> RunService:
        with self._resources_lock:
            if source not in self._runtimes:
                self._runtimes[source] = open_runtime(
                    self._directory(source), live=source == "live", search=True,
                )
            return self._runtimes[source].service

    def store_if_present(self, source: Source) -> EvidenceStore | None:
        with self._resources_lock:
            if source in self._runtimes:
                return self._runtimes[source].service.store
            if source not in self._stores:
                path = self._directory(source) / "evidence.db"
                if not path.is_file():
                    return None
                self._stores[source] = EvidenceStore(path)
            return self._stores[source]

    def store(self, source: Source) -> EvidenceStore:
        store = self.store_if_present(source)
        if store is None:
            raise ServiceError("brief_not_available")
        return store

    def live_configured(self) -> bool:
        with self._resources_lock:
            if "live" in self._runtimes:
                return True
            try:
                Settings.from_env()
            except ValueError:
                return False
            return True

    def activity(self, key: RunKey) -> Activity:
        with self._jobs_lock:
            job = self._jobs.get(key)
            if job is None:
                return Activity()
            return Activity(
                active=job.active, operation=job.operation,
                events=list(job.events), error_code=job.error_code,
            )

    def submit(
        self, key: RunKey, operation: Operation, signature: str, action: RunAction, *,
        admit: Callable[[], None] | None = None,
    ) -> None:
        with self._jobs_lock:
            for other_key, job in self._jobs.items():
                if job.active and other_key[0] == key[0]:
                    if other_key == key and job.operation == operation and job.signature == signature:
                        if admit is not None:
                            admit()
                        return
                    raise ServiceError("run_in_progress")
            if admit is not None:
                admit()
            previous = self._jobs.pop(key, None)
            events = deque(previous.events if previous else (), maxlen=24)
            job = Job(operation, signature, events)
            self._jobs[key] = job
            if len(self._jobs) > 32:
                finished = next(item for item, value in self._jobs.items() if not value.active)
                del self._jobs[finished]
            self._executor.submit(self._execute, job, action)

    def _execute(self, job: Job, action: RunAction) -> None:
        def progress(event: RunProgress) -> None:
            with self._jobs_lock:
                job.events.append(event)

        code = None
        try:
            action(progress)
        except (ServiceError, InvalidSavedBrief) as error:
            code = str(error)
        except STORAGE_ERRORS:
            code = "storage_unavailable"
        except Exception as error:  # noqa: BLE001 - Contain failures at the worker boundary.
            _LOG.error("Scout worker error type=%s", type(error).__name__)
            code = "action_failed"
        finally:
            with self._jobs_lock:
                job.active = False
                job.error_code = code

    def close(self) -> None:
        self._executor.shutdown(wait=True)
        for runtime in self._runtimes.values():
            runtime.close()
