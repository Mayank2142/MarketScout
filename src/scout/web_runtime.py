"""Bound the HTTP worker and keep SQLite checkpoints authoritative."""

import logging
import sqlite3
from collections import deque
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Lock

from pydantic import Field

from .brief_questions import BriefAssistant
from .config import Settings
from .contracts import Contract
from .evidence import EvidenceStore, IncompatibleEvidenceSchema, InvalidSavedBrief
from .run_journal import Admission, Operation, RunAction, RunJournal, RunKey, Source
from .runtime import Runtime, open_runtime
from .service import RunService, ServiceError
from .state import RunProgress

STORAGE_ERRORS = (OSError, sqlite3.DatabaseError, IncompatibleEvidenceSchema)
_LOG = logging.getLogger(__name__)


class Activity(Contract):
    active: bool = False
    recoverable: bool = False
    operation: Operation | None = None
    events: list[RunProgress] = Field(default_factory=list)
    error_code: str | None = None


@dataclass
class Job:
    action: RunAction
    events: deque[RunProgress] = field(default_factory=lambda: deque(maxlen=24))
    active: bool = True
    error_code: str | None = None


class WebRuntime:
    """One local process with one permitted action for each source."""

    def __init__(
        self, directory: Path, *, journal_path: Path | None = None,
        reserve_outbound: Callable[[str], bool] | None = None,
    ):
        self.directory = directory
        self.journal = RunJournal(journal_path or directory / "web.db")
        self._reserve_outbound = reserve_outbound
        self.assistant = BriefAssistant()
        self._runtimes: dict[Source, Runtime] = {}
        self._stores: dict[Source, EvidenceStore] = {}
        self._resources_lock = Lock()
        self._jobs: dict[RunKey, Job] = {}
        self._jobs_lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scout")

    def _directory(self, source: Source) -> Path:
        return self.directory / "search-fixtures" if source == "fixture" else self.directory

    def checkpoint_path(self, source: Source) -> Path:
        return self._directory(source) / "checkpoints.db"

    def service(self, source: Source) -> RunService:
        with self._resources_lock:
            if source not in self._runtimes:
                self._runtimes[source] = open_runtime(
                    self._directory(source), live=source == "live", search=True,
                    reserve_outbound=self._reserve_outbound if source == "live" else None,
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
            pending = self.journal.pending(key) if job is None or not job.active else None
            action = job.action if job else pending
            return Activity(
                active=bool(job and job.active), recoverable=pending is not None,
                operation=action.operation if action else None,
                events=list(job.events) if job else [], error_code=job.error_code if job else None,
            )

    def submit(self, key: RunKey, action: RunAction, *, admit: Admission | None = None) -> None:
        with self._jobs_lock:
            pending = self.journal.pending(key)
            if pending is not None:
                if action.operation == "recover":
                    action = pending
                elif pending != action:
                    raise ServiceError("saved_action_pending")
            for other_key, job in self._jobs.items():
                if job.active and other_key[0] == key[0]:
                    if other_key == key and job.action == action:
                        return
                    raise ServiceError("run_in_progress")
            self.journal.accept(key, action, admit)
            previous = self._jobs.pop(key, None)
            events = deque(previous.events if previous else (), maxlen=24)
            job = Job(action, events)
            self._jobs[key] = job
            if len(self._jobs) > 32:
                finished = next(item for item, value in self._jobs.items() if not value.active)
                del self._jobs[finished]
            try:
                self._executor.submit(self._execute, key, job, pending is not None)
            except RuntimeError:
                # Admission is already durable. A later request can recover it.
                job.active = False

    def _execute(self, key: RunKey, job: Job, replay: bool) -> None:
        def progress(event: RunProgress) -> None:
            with self._jobs_lock:
                job.events.append(event)

        code = None
        settled = False
        try:
            source, run_id = key
            service = self.service(source)
            action = job.action
            if action.operation == "start":
                service.start(action.payload["request"], run_id=run_id, on_progress=progress)
                if replay:
                    service.recover(run_id, on_progress=progress)
            elif action.operation == "recover" or (
                replay and service.inspect(run_id).interrupt_id != action.payload["interrupt_id"]
            ):
                # A consumed interrupt has a successor checkpoint. Replay from there.
                service.recover(run_id, on_progress=progress)
            elif action.operation == "resume":
                service.resume(
                    run_id, action.payload["interrupt_id"], action.payload["answers"],
                    on_progress=progress,
                )
            else:
                service.cancel(run_id, action.payload["interrupt_id"])
            settled = True
        except ServiceError as error:
            code = str(error)
            settled = code not in {"run_configuration_changed", "run_in_progress"}
        except InvalidSavedBrief as error:
            code = str(error)
        except STORAGE_ERRORS:
            code = "storage_unavailable"
        except Exception as error:  # noqa: BLE001 - Contain failures at the worker boundary.
            _LOG.error("Scout worker error type=%s", type(error).__name__)
            code = "action_failed"
        finally:
            if settled:
                try:
                    self.journal.finish(key, job.action)
                except STORAGE_ERRORS:
                    code = "storage_unavailable"
            with self._jobs_lock:
                job.active = False
                job.error_code = code

    def close(self) -> None:
        self._executor.shutdown(wait=True)
        for runtime in self._runtimes.values():
            runtime.close()
