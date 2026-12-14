import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from pathlib import Path
from threading import Lock
from uuid import UUID, uuid4

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from .config import OPENAI_ADAPTER, Limits, ModelProvider
from .contracts import (
    ApprovePlan,
    EditPlanScope,
    MarketBrief,
    PlanDecision,
    RevisePlanScope,
    SearchPlan,
)
from .evidence import EvidenceStore, fingerprint
from .graph import IntakeAdapter, SearchBoundary, build_graph
from .models import MODEL_DEFAULTS, PROMPT_VERSIONS, ModelCallable
from .policy import source_policy
from .render import ReportUnavailable, finding_evidence, render_export
from .search import CATALOG_VERSION, NORMALIZATION_VERSION, SearchAdapters
from .state import ResumeInput, RunProgress, RunSnapshot

ProgressCallback = Callable[[RunProgress], None]
_EVIDENCE_STAGES = {
    "fetch_page", "review_postings", "ready_for_analysis", "search_failed", "brief_saved",
}


class CheckpointConnection(sqlite3.Connection):
    before_commit: Callable[[], None] | None = None

    def commit(self):
        if self.in_transaction and self.before_commit:
            try:
                self.before_commit()
            except Exception:
                self.rollback()
                raise
        super().commit()


class ServiceError(ValueError):
    """A safe status code suitable for a CLI or UI."""


class RunService:
    def __init__(
        self,
        directory: Path,
        intake: IntakeAdapter,
        *,
        countries: frozenset[str],
        model_version: str,
        model_provider: ModelProvider = "gemini",
        paid_intake: bool = False,
        limits: Limits | None = None,
        fetch_page: SearchBoundary | None = None,
        search_adapters: SearchAdapters | None = None,
        analysis_adapter: ModelCallable | None = None,
        local_analysis: bool = False,
        reserve_outbound: Callable[[str], bool] | None = None,
        review_workers: int = 2,
    ):
        if fetch_page is not None and search_adapters is not None:
            raise ValueError("Choose one search execution boundary.")
        if analysis_adapter is not None and search_adapters is None:
            raise ValueError("Analysis requires a jobs search execution boundary.")
        limits = limits or Limits()
        if review_workers not in (1, 2):
            raise ValueError("Use one or two review workers.")
        provider = search_adapters.provider.name if search_adapters else ("Adzuna" if paid_intake else "FixtureJobs")
        policy = source_policy("live" if paid_intake else "fixture", provider)
        policy.require("store")
        if search_adapters:
            policy.require("manual_search")
        self._review_workers = review_workers
        # A long description can force a separate review batch even with a high batch-size limit.
        self._recursion_limit = 48 + (4 + 3 * limits.page_size) * limits.pages + 4 * limits.jobs_calls
        self._can_review_plan = search_adapters is not None
        self.store = EvidenceStore(directory / "evidence.db", reserve_outbound=reserve_outbound)
        self._checkpoint = sqlite3.connect(
            directory / "checkpoints.db", timeout=5, check_same_thread=False, factory=CheckpointConnection,
        )
        try:
            self._checkpoint.execute("PRAGMA journal_mode=WAL")
            self._graph = build_graph(
                self.store, intake, countries, SqliteSaver(self._checkpoint),
                model_budget=limits.model_calls, paid_intake=paid_intake,
                local_intake=model_version == "local-title-v1",
                fetch_page=fetch_page, search_adapters=search_adapters, limits=limits,
                analysis_adapter=analysis_adapter, local_analysis=local_analysis,
            )
        except sqlite3.DatabaseError:
            self._checkpoint.close()
            raise
        self._lock = Lock()
        self._latest: dict[str, RunSnapshot] = {}
        self._configuration = {
            "provider": provider,
            "policy_version": policy.revision,
            "catalog_version": CATALOG_VERSION,
            "normalization_version": NORMALIZATION_VERSION,
            "model_config": dict(MODEL_DEFAULTS) if paid_intake else {"adapter": "offline"},
            "prompt_versions": dict(PROMPT_VERSIONS) if paid_intake else {"adapter": "fixture-v1"},
            "model": model_version,
            "mode": "live_intake" if paid_intake else "fixture",
            "countries": sorted(countries),
            "prompt_version": PROMPT_VERSIONS["intake"],
            "formula_version": "v2",
            "limits": asdict(limits),
        }
        if paid_intake and model_provider == "openai":
            self._configuration["model_config"]["adapter"] = OPENAI_ADAPTER
        if search_adapters is not None:
            self._configuration["search_version"] = "v1"
        if model_version == "local-title-v1" or local_analysis:
            self._configuration.update(model_config={"adapter": "catalog-v1"},
                                       prompt_versions={"adapter": "catalog-v1"})
        if local_analysis:
            self._configuration["analysis_version"] = "local-title-v1"
        elif analysis_adapter is not None:
            self._configuration["analysis_version"] = "v1"

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        with self._lock:
            self._checkpoint.close()

    @contextmanager
    def _exclusive(self) -> Iterator[None]:
        # A status read for the previous city can still be decoding its checkpoint
        # when the dispatcher starts the next one. Allow that short read to finish.
        if not self._lock.acquire(timeout=5):
            raise ServiceError("run_in_progress")
        try:
            yield
        finally:
            self._lock.release()

    def _thread(self, run_id: str) -> dict:
        return {"configurable": {"thread_id": run_id}, "recursion_limit": self._recursion_limit}

    @staticmethod
    def _interrupts(checkpoint) -> list:
        return [item for task in checkpoint.tasks for item in task.interrupts]

    def _snapshot(self, run_id: str, checkpoint) -> RunSnapshot:
        if not checkpoint.values:
            raise ServiceError("run_not_found")
        if "revoked_utc" in self.store.manifest(run_id):
            raise ServiceError("run_not_found")
        state = checkpoint.values
        pending = self._interrupts(checkpoint)
        active = pending[0] if pending else None
        prompt = active.value if active else {}
        plan = prompt.get("plan") if prompt.get("kind") == "search_plan" else None
        stage = state["stage"]
        if active:
            stage = "search_plan_interrupt" if plan else "clarify_interrupt"
        counts = self.store.usage(run_id)
        if "fetched_rows" in state:
            counts["fetched_rows"] = state["fetched_rows"]
        if "search_route" in state:
            dispositions = self.store.dispositions(run_id)
            pages = self.store.pages(run_id)
            counts["pages"] = len(pages)
            counts["unique_postings"] = sum(
                count for name, count in dispositions.items() if not name.startswith("reason:")
            )
            counts["candidate_ads"] = dispositions.get("candidate", 0)
            counts["accepted_ads"] = dispositions.get("accepted", 0)
            counts["reviewed_ads"] = self.store.reviewed_count(run_id)
            relevance_excluded = dispositions.get("reason:role_irrelevant", 0)
            counts["scope_excluded_ads"] = dispositions.get("excluded", 0) - relevance_excluded
            counts["relevance_excluded_ads"] = relevance_excluded
            counts["unreviewed_ads"] = dispositions.get("analysis_incomplete", 0) + counts["candidate_ads"]
            counts["duplicate_url_ads"] = dispositions.get("duplicate", 0)
            counts["duplicate_source_rows"] = sum(page["repeated_source_ids"] for page in pages)
            counts["invalid_rows"] = sum(page["invalid_rows"] for page in pages)
        snapshot = RunSnapshot(
            run_id=run_id,
            status="waiting_input" if active else state["status"],
            stage=stage,
            clarification_round=state.get("clarification_round", 0),
            scope=state.get("scope"),
            pending_questions=prompt.get("questions", []),
            pending_plan=plan,
            unresolved_questions=(
                state.get("question_candidates", []) if state["status"] == "needs_input" else []
            ),
            interrupt_id=active.id if active else None,
            as_of_utc=state.get("as_of_utc"),
            error_code=state.get("error_code"),
            progress_counts=counts,
            search_stop_reason=state.get("search_stop_reason"),
            search_incomplete=state.get("search_incomplete", False),
            brief_available=self.store.brief(run_id) is not None,
        )
        self._latest[run_id] = snapshot
        return snapshot

    def _same_configuration(self, manifest: dict):
        if any(manifest.get(key) != value for key, value in self._configuration.items()):
            raise ServiceError("run_configuration_changed")

    def _execute(
        self, run_id: str, graph_input: dict | Command | None, config: dict,
        on_progress: ProgressCallback | None,
    ) -> RunSnapshot:
        if on_progress is None:
            self._graph.invoke(graph_input, config)
        else:
            stage = self._latest[run_id].stage
            progress = RunProgress(run_id=run_id, stage=stage)
            on_progress(progress)
            for chunk in self._graph.stream(graph_input, config, stream_mode="updates", version="v2"):
                for node, update in chunk["data"].items():
                    if node == "__interrupt__":
                        changes = {"stage": "waiting_input"}
                    elif isinstance(update, dict):
                        changes = {"stage": update.get("stage", node)}
                        if "search_round" in update:
                            changes["search_round"] = update["search_round"]
                        if changes["stage"] in _EVIDENCE_STAGES:
                            counts = self.store.dispositions(run_id)
                            changes.update(
                                pages=len(self.store.pages(run_id)),
                                reviewed_ads=self.store.reviewed_count(run_id),
                                accepted_ads=counts.get("accepted", 0),
                            )
                    else:
                        continue
                    next_progress = progress.model_copy(update=changes)
                    if next_progress != progress:
                        progress = next_progress
                        self._latest[run_id] = RunSnapshot(
                            run_id=run_id, status="running", stage=progress.stage,
                            progress_counts={
                                "pages": progress.pages, "reviewed_ads": progress.reviewed_ads,
                                "accepted_ads": progress.accepted_ads,
                            },
                        )
                        on_progress(progress)
        return self._snapshot(run_id, self._graph.get_state(config))

    def start(
        self, request: str, *, run_id: str | None = None,
        review_search_plan: bool = False, preferred_currency: str | None = None, batch_plan: dict | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> RunSnapshot:
        request = request.strip()
        if not request or len(request) > 4000:
            raise ServiceError("invalid_request")
        if review_search_plan and not self._can_review_plan:
            raise ServiceError("search_plan_unavailable")
        try:
            run_id = str(UUID(run_id)) if run_id else str(uuid4())
        except ValueError:
            raise ServiceError("invalid_run_id") from None
        config = self._thread(run_id)
        with self._exclusive():
            try:
                manifest = self.store.manifest(run_id)
            except KeyError:
                manifest = {
                    **self._configuration, "request_fingerprint": fingerprint(request),
                    "review_search_plan": review_search_plan, "preferred_currency": preferred_currency,
                    "review_workers": self._review_workers,
                    "batch_plan": batch_plan,
                }
                self.store.start(run_id, manifest)
            else:
                if (manifest.get("batch_plan") != batch_plan or manifest.get("request_fingerprint") != fingerprint(request)
                        or manifest.get("review_search_plan", False) != review_search_plan):
                    raise ServiceError("conflicting_request")
                checkpoint = self._graph.get_state(config)
                if checkpoint.values:
                    return self._snapshot(run_id, checkpoint)
                self._same_configuration(manifest)
                if any(self.store.usage(run_id).values()):
                    raise ServiceError("checkpoint_missing_with_provider_activity")
            self._latest[run_id] = RunSnapshot(run_id=run_id, status="running", stage="intake")
            return self._execute(run_id, {
                "run_id": run_id, "raw_request": request, "status": "running", "stage": "intake",
                "clarification_round": 0, "exchanges": [],
                "review_search_plan": review_search_plan,
                "preferred_currency": manifest.get("preferred_currency"),
                "approved_plan": batch_plan, "proposed_plan": batch_plan,
                "review_workers": manifest.get("review_workers", 1),
            }, config, on_progress)

    def inspect(self, run_id: str) -> RunSnapshot:
        if not self._lock.acquire(blocking=False):
            if run_id in self._latest:
                if "revoked_utc" in self.store.manifest(run_id):
                    raise ServiceError("run_not_found")
                return self._latest[run_id]
            raise ServiceError("run_in_progress")
        try:
            return self._snapshot(run_id, self._graph.get_state(self._thread(run_id)))
        finally:
            self._lock.release()

    def resume(
        self, run_id: str, interrupt_id: str, answers: dict[str, str], *,
        on_progress: ProgressCallback | None = None,
    ) -> RunSnapshot:
        return self._resume(run_id, interrupt_id, answers, cancel=False, on_progress=on_progress)

    def cancel(self, run_id: str, interrupt_id: str) -> RunSnapshot:
        return self._resume(run_id, interrupt_id, {}, cancel=True)

    def review_plan(
        self, run_id: str, interrupt_id: str, decision: PlanDecision, *,
        on_progress: ProgressCallback | None = None,
    ) -> RunSnapshot:
        return self._resume(
            run_id, interrupt_id, {}, cancel=False, decision=decision, on_progress=on_progress,
        )

    def brief(self, run_id: str) -> MarketBrief:
        brief = self.store.brief(run_id)
        if brief is None:
            raise ServiceError("brief_not_available")
        return brief

    def export(self, run_id: str, format_name: str) -> str:
        try:
            return render_export(self.store, run_id, format_name)
        except ReportUnavailable as error:
            raise ServiceError(str(error)) from None

    def evidence(self, run_id: str, finding_id: str) -> dict:
        try:
            return finding_evidence(self.store, run_id, finding_id)
        except ReportUnavailable as error:
            raise ServiceError(str(error)) from None

    def recover(
        self, run_id: str, *, on_progress: ProgressCallback | None = None,
    ) -> RunSnapshot:
        config = self._thread(run_id)
        with self._exclusive():
            checkpoint = self._graph.get_state(config)
            current = self._snapshot(run_id, checkpoint)
            if self._interrupts(checkpoint) or not checkpoint.next:
                return current
            self._same_configuration(self.store.manifest(run_id))
            return self._execute(run_id, None, config, on_progress)

    def _resume(
        self, run_id: str, interrupt_id: str, answers: dict[str, str], *,
        cancel: bool, decision: PlanDecision | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> RunSnapshot:
        config = self._thread(run_id)
        with self._exclusive():
            checkpoint = self._graph.get_state(config)
            if not checkpoint.values:
                raise ServiceError("run_not_found")
            active = self._interrupts(checkpoint)
            if len(active) != 1 or active[0].id != interrupt_id:
                raise ServiceError("stale_interrupt")
            manifest = self.store.manifest(run_id)
            if (manifest.get("formula_version") == "v1" or "policy_version" not in manifest) and not (
                checkpoint.values.get("as_of_utc")
            ):
                # Paused intake and approval have no job evidence to reclassify.
                upgraded = {**manifest, "formula_version": "v2"}
                for key in ("catalog_version", "normalization_version", "model_config",
                            "prompt_versions", "policy_version"):
                    if key not in upgraded:
                        upgraded.setdefault("unknown_before_resume", []).append(key)
                        upgraded[key] = self._configuration[key]
                self._same_configuration(upgraded)
                self.store.upgrade_pending_manifest(run_id, manifest, upgraded)
            else:
                self._same_configuration(manifest)
            prompt = active[0].value
            is_plan = prompt.get("kind") == "search_plan"
            if not cancel and is_plan != (decision is not None):
                raise ServiceError("wrong_interrupt_kind")
            approved_plan = None
            revised_request = None
            edited_scope = None
            if isinstance(decision, ApprovePlan):
                try:
                    approved_plan = decision.apply(SearchPlan.model_validate(prompt["plan"]))
                except ValueError:
                    raise ServiceError("invalid_search_plan") from None
            elif isinstance(decision, RevisePlanScope):
                revised_request = decision.request
            elif isinstance(decision, EditPlanScope):
                edited_scope = decision
            elif not cancel:
                expected = {question["id"] for question in prompt["questions"]}
                if answers.keys() != expected or any(
                    not isinstance(text, str) or not text.strip() or len(text) > 1000
                    for text in answers.values()
                ):
                    raise ServiceError("invalid_answers")
                answers = {key: value.strip() for key, value in answers.items()}
            payload = ResumeInput(
                interrupt_id=interrupt_id, answers=answers, cancel=cancel,
                approved_plan=approved_plan, revised_request=revised_request, edited_scope=edited_scope,
            )
            self._latest[run_id] = RunSnapshot(run_id=run_id, status="running", stage="resume")
            command = Command(resume={interrupt_id: payload.model_dump()})
            return self._execute(run_id, command, config, on_progress)
