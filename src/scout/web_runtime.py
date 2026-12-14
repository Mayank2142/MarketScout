"""Bound the HTTP worker and keep SQLite checkpoints authoritative."""

import logging
import sqlite3
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event, Lock, Thread

from langgraph.store.sqlite import SqliteStore
from pydantic import Field, TypeAdapter

from . import policy
from .brief_questions import BriefAssistant
from .config import OPENAI_ADAPTER, ModelProvider, ModelSettings
from .contracts import Contract, PlanDecision
from .evidence import EvidenceStore, IncompatibleEvidenceSchema, InvalidSavedBrief
from .run_journal import ACTIVE, Admission, Claim, Operation, RunAction, RunJournal, RunKey, Source
from .runtime import ProviderSetupError, Runtime, open_runtime
from .service import RunService, ServiceError
from .shared import SharedConfig
from .state import RunProgress

STORAGE_ERRORS = (OSError, sqlite3.DatabaseError, IncompatibleEvidenceSchema)
_LOG = logging.getLogger(__name__)
_PLAN_DECISION = TypeAdapter(PlanDecision)


class Activity(Contract):
    state: str | None = None
    uncertain_calls: int = 0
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
        shared: SharedConfig | None = None,
    ):
        self.directory = directory
        self.journal = RunJournal(journal_path or directory / "web.db", shared)
        with ExitStack() as resources:
            self._preferences = resources.enter_context(
                SqliteStore.from_conn_string(str(self.journal.path)),
            )
            self._preferences.setup()
            self._preference_resources = resources.pop_all()
        self.assistant = BriefAssistant()
        self._openai_assistant = BriefAssistant("openai")
        self._runtimes: dict[tuple[Source, ModelProvider], Runtime] = {}
        self._stores: dict[Source, EvidenceStore] = {}
        self._resources_lock = Lock()
        self._jobs: dict[RunKey, Job] = {}
        self._jobs_lock = Lock()
        self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="scout")

        self._closing = Event()
        self._dispatching = set()
        with self._jobs_lock, self.journal.connect() as db:
            for row in db.execute("SELECT DISTINCT source FROM dispatch WHERE state='queued'"):
                if row[0] == "live" or policy.OFFLINE_TESTS:
                    self._kick(row[0])

    @staticmethod
    def _preference_namespace(account: str | None) -> tuple[str, ...]:
        return ("preferences", "local") if account is None else ("preferences", "accounts", account)

    def model_provider(self, account: str | None) -> ModelProvider:
        item = self._preferences.get(self._preference_namespace(account), "model_provider")
        return item.value["provider"] if item else "gemini"

    def set_model_provider(self, account: str | None, provider: ModelProvider) -> None:
        self._preferences.put(self._preference_namespace(account), "model_provider", {"provider": provider})

    def assistant_for(self, account: str | None) -> BriefAssistant:
        return self._openai_assistant if self.model_provider(account) == "openai" else self.assistant

    def run_provider(self, source: Source, run_id: str, default: ModelProvider = "gemini") -> ModelProvider:
        # Admission precedes the first graph checkpoint. After start, the manifest owns the choice.
        if source != "live":
            return "gemini"
        pending = self.journal.pending((source, run_id))
        if pending and pending.operation == "start":
            return pending.payload.get("model_provider", "gemini")
        store = self.store_if_present(source)
        if store and store.has_run(run_id):
            adapter = store.manifest(run_id).get("model_config", {}).get("adapter")
            return "openai" if adapter == OPENAI_ADAPTER else "gemini"
        return default

    def preferred_currency(self, account: str | None) -> str | None:
        item = self._preferences.get(self._preference_namespace(account), "currency")
        return item.value["code"] if item is not None else None

    def set_preferred_currency(self, account: str | None, currency: str | None) -> None:
        namespace = self._preference_namespace(account)
        if currency is None:
            self._preferences.delete(namespace, "currency")
        else:
            self._preferences.put(namespace, "currency", {"code": currency})

    def _directory(self, source: Source) -> Path:
        return self.directory / "search-fixtures" if source == "fixture" else self.directory

    def checkpoint_path(self, source: Source) -> Path:
        return self._directory(source) / "checkpoints.db"

    def service(self, source: Source, provider: ModelProvider = "gemini") -> RunService:
        key = (source, provider)
        if provider == "openai":
            try:
                ModelSettings.from_env(provider)
            except ValueError as exc:
                raise ProviderSetupError("configuration_required", str(exc)) from None
        with self._resources_lock:
            if key not in self._runtimes:
                self._runtimes[key] = open_runtime(
                    self._directory(source), live=source == "live", search=True, model_provider=provider,
                )
            return self._runtimes[key].service

    def store_if_present(self, source: Source) -> EvidenceStore | None:
        if source == "fixture" and not policy.OFFLINE_TESTS:
            return None
        with self._resources_lock:
            for (kind, _), runtime in self._runtimes.items():
                if kind == source:
                    return runtime.service.store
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

    def activity(self, key: RunKey) -> Activity:
        with self._jobs_lock:
            row = self.journal.row(key)
            pending = self.journal.pending(key)
            job = self._jobs.get(key)
            state = row["state"] if row else None
            active = state in ACTIVE and key[0] in self._dispatching
            return Activity(
                active=active, recoverable=bool(pending and not active),
                operation=pending.operation if pending else job.action.operation if job else None,
                events=list(job.events) if job else [], state=state,
                error_code=row["error"] if row else None,
                uncertain_calls=row["uncertain"] if row else 0,
            )

    def _kick(self, source):
        if self._closing.is_set() or source in self._dispatching:
            return
        self._dispatching.add(source)
        try:
            self._executor.submit(self._drain, source)
        except RuntimeError:
            self._dispatching.remove(source)

    def submit(self, key: RunKey, action: RunAction, *, owner="@local", admit: Admission | None = None) -> None:
        self.enqueue([(key, action, admit)], owner)

    def enqueue(self, items, owner, batch=None):
        with self._jobs_lock:
            self.journal.accept(items, owner, batch)
            self._kick(items[0][0][0])

    def _drain(self, source):
        while True:
            with self._jobs_lock:
                if self._closing.is_set():
                    self._dispatching.discard(source)
                    return
                try:
                    claim = self.journal.claim(source)
                    if not claim:
                        with self.journal.connect() as db:
                            queued = db.execute("SELECT 1 FROM dispatch WHERE source=? AND state='queued'",
                                                (source,)).fetchone()
                        if not queued:
                            self._dispatching.discard(source)
                            return
                except STORAGE_ERRORS:
                    _LOG.warning("Dispatcher storage unavailable")
                    claim = None
            if not claim:
                self._closing.wait(1)
                continue
            stop = Event()

            def heartbeat(current=claim, done=stop):
                while not done.wait(20):
                    try:
                        self.journal.renew(current)
                    except STORAGE_ERRORS:
                        _LOG.warning("Dispatch lease refresh unavailable")

            timer = Thread(target=heartbeat, daemon=True)
            timer.start()
            try:
                self._execute(claim)
            finally:
                stop.set()
                timer.join()

    def _unconfirmed(self, key: RunKey, store: EvidenceStore) -> int:
        # A crash can leave a journal charge without the corresponding evidence transaction.
        row = self.journal.row(key)
        usage = store.usage(key[1])
        missing = sum(max(0, row[k] - usage[k + "_calls"]) for k in ("jobs", "model"))
        return usage["unfinished_calls"] + missing

    def _execute(self, claim: Claim):
        key = claim.key
        source, run_id = key
        action = claim.action
        with self._jobs_lock:
            previous = self._jobs.pop(key, None)
            job = Job(action, deque(previous.events if previous else (), maxlen=24))
            self._jobs[key] = job
            if len(self._jobs) > 32:
                del self._jobs[next(k for k, v in self._jobs.items() if not v.active)]

        def progress(event: RunProgress) -> None:
            self.journal.guard(claim)
            with self._jobs_lock:
                job.events.append(event)

        state, code, uncertain, parked = "failed", None, 0, False
        service = None
        try:
            self.journal.guard(claim)
            service = self.service(source, self.run_provider(source, run_id))
            store = service.store
            store.before_commit = lambda: self.journal.guard(claim, settling=True)
            store._reserve_outbound = lambda kind: self.journal.reserve(claim, kind)
            service._checkpoint.before_commit = lambda: self.journal.guard(claim, settling=True)
            uncertain = self._unconfirmed(key, store)
            if uncertain:
                raise ServiceError("uncertain_provider_call")
            if action.operation == "start":
                payload = {k: v for k, v in action.payload.items() if k != "model_provider"}
                result = service.start(**payload, run_id=run_id, on_progress=progress)
                if claim.replay:
                    result = service.recover(run_id, on_progress=progress)
            elif action.operation == "recover" or (
                claim.replay and service.inspect(run_id).interrupt_id != action.payload["interrupt_id"]
            ):
                result = service.recover(run_id, on_progress=progress)
            elif action.operation == "resume" and "plan" in action.payload:
                result = service.review_plan(
                    run_id, action.payload["interrupt_id"],
                    _PLAN_DECISION.validate_python(action.payload["plan"]), on_progress=progress,
                )
            elif action.operation == "resume":
                result = service.resume(
                    run_id, action.payload["interrupt_id"], action.payload["answers"], on_progress=progress,
                )
            else:
                result = service.cancel(run_id, action.payload["interrupt_id"])
            state = result.status
            if state == "failed":
                code = result.error_code or result.search_stop_reason
        except ServiceError as error:
            code = str(error)
            if code == "run_cancelled":
                state, code = "cancelled", None
            elif code in {"run_configuration_changed", "run_in_progress", "live_disabled"}:
                parked = True
            elif action.operation in ("resume", "cancel") and service:
                try:
                    state = service.inspect(run_id).status
                except ServiceError:
                    pass
        except ProviderSetupError:
            code, parked = "live_unavailable", True
        except InvalidSavedBrief as error:
            code = str(error)
        except STORAGE_ERRORS:
            code, parked = "storage_unavailable", True
        except Exception as error:  # noqa: BLE001 - Contain failures at the worker boundary.
            _LOG.error("Scout worker error type=%s", type(error).__name__)
            code, parked = "action_failed", True
        finally:
            if service:
                service.store.before_commit = None
                service.store._reserve_outbound = None
                service._checkpoint.before_commit = None
            with self._jobs_lock:
                try:
                    if service:
                        uncertain = self._unconfirmed(key, service.store)
                    self.journal.finish(claim, state, code, uncertain, parked)
                except (ServiceError, *STORAGE_ERRORS):
                    # A stale worker cannot settle. Preserve the payload for reconciliation.
                    _LOG.warning("Dispatch settlement deferred")
                    self.journal.park_expired(claim)
                job.active = False

    def close(self) -> None:
        self._closing.set()
        self._executor.shutdown(wait=True)
        for runtime in self._runtimes.values():
            runtime.close()
        self._preference_resources.close()
