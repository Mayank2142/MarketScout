"""Validated jobs search, with checkpointable selection and page cursors."""

import json
import random
import time
from collections.abc import Callable
from dataclasses import dataclass

from .adzuna import safe_source_url
from .config import Limits
from .contracts import HiringRequest, SearchPlan, SearchQuery, ToolProposal
from .evidence import EvidenceStore, fingerprint
from .grounding import SKILL_ALIASES, exclude_reason, normalized, parse_date
from .india import CITIES, CITY_NAMES, METROS, ROLES, alternatives_for
from .intent import market_boundary
from .models import ModelError, ModelResult, search_jobs
from .ports import JobProvider, ProviderError
from .state import ScoutState

SelectAdapter = Callable[[dict], ModelResult]
MAX_EXPANSIONS = 2
DEFAULT_SEARCH_WINDOW_DAYS = 30
MAX_PAGE_ATTEMPTS = 3
MAX_RETRY_DELAY = 8.0

_TITLE_VARIANTS = {
    "data analyst": ("Data Analytics Analyst", "Analytics Analyst"),
    "mechanical engineer": ("Mechanical Design Engineer", "Mechanical Engineering Specialist"),
    "software engineer": ("Software Developer", "Software Development Engineer"),
}


CATALOG_VERSION = fingerprint({
    "india_states": CITIES, "metros": METROS, "places": CITY_NAMES, "skills": SKILL_ALIASES,
    "general": _TITLE_VARIANTS,
    "india": {alias: (role.title, role.variants, role.skills) for alias, role in ROLES.items()},
})
NORMALIZATION_VERSION = fingerprint({
    "rules": "v13-qualification-choices-eligibility-pay-geography-schedule-and-skill-exceptions", "skills": SKILL_ALIASES, "cities": CITY_NAMES,
})


@dataclass(frozen=True)
class SearchAdapters:
    selector: SelectAdapter | None
    provider: JobProvider
    pause: Callable[[float], None] = time.sleep


def approved_queries(scope: HiringRequest, round_number: int) -> list[SearchQuery]:
    alternatives = (
        alternatives_for(scope.role) if scope.country == "in"
        else _TITLE_VARIANTS.get(normalized(scope.role), alternatives_for(scope.role))
    )
    if round_number == 0:
        titles = (scope.role,)
    elif round_number == 1:
        titles = alternatives
    else:
        titles = (scope.role, *alternatives[:1]) if scope.days is None else alternatives

    days = scope.days if scope.days is not None else (60 if round_number == 2 else DEFAULT_SEARCH_WINDOW_DAYS)
    return [
        SearchQuery(country=scope.country, title=title, location=scope.location, days=days)
        for title in titles
    ]


def propose_search(scope: HiringRequest, target_ads: int) -> SearchPlan:
    return SearchPlan(
        scope=scope, target_ads=target_ads,
        rounds=[approved_queries(scope, number) for number in range(MAX_EXPANSIONS + 1)],
    )


def page_status(receipts: list[dict]) -> tuple[bool, bool]:
    """Return (exhausted, incomplete) for the pages of one query in cursor order."""
    last = receipts[-1]
    ids = last["posting_ids"]
    repeated = bool(ids) and any(page["posting_ids"] == ids for page in receipts[:-1])
    empty = last["returned_rows"] == 0
    exhausted = last["exhausted"] or empty
    incomplete = repeated
    total = last["provider_total"]
    if total is not None:
        seen = {pid for page in receipts for pid in page["posting_ids"]}
        stable = all(page["provider_total"] in (None, total) for page in receipts)
        exhausted |= stable and len(seen) >= total
        incomplete |= empty and len(seen) < total
    return exhausted and not incomplete, incomplete


def query_counts(plan: SearchPlan, pages: list[dict]) -> dict[str, int]:
    approved = {fingerprint(q.model_dump(mode="json")) for group in plan.rounds for q in group}
    receipts: dict[str, list[dict]] = {}
    for page in pages:
        key = fingerprint(page["query"])
        if key in approved:
            receipts.setdefault(key, []).append(page)
    return {
        "approved_queries": len(approved),
        "retrieved_queries": len(receipts),
        "exhausted_queries": sum(
            page_status(group)[0] and not any(p["invalid_rows"] for p in group)
            for group in receipts.values()
        ),
    }


class SearchWorkflow:
    def __init__(
        self, store: EvidenceStore, adapters: SearchAdapters, limits: Limits, *, review_enabled=False,
    ):
        self.store = store
        self.adapters = adapters
        self.limits = limits
        self.review_enabled = review_enabled

    @staticmethod
    def _key(query: SearchQuery, cutoff: str) -> str:
        return fingerprint({"query": query.model_dump(mode="json"), "cutoff": cutoff})

    def prepare(self, state: ScoutState, *, first_round: int = 0) -> dict:
        scope = HiringRequest.model_validate(state["scope"])
        if scope.country not in self.adapters.provider.countries:
            return self._stop(state, "unsupported_country", failure=True)
        tried = set(state.get("searched_query_keys", []))
        plan = SearchPlan.model_validate(state["approved_plan"]) if state.get("approved_plan") else None
        end = len(plan.rounds) if plan else MAX_EXPANSIONS + 1
        for round_number in range(first_round, end):
            eligible = [
                query for query in (plan.rounds[round_number] if plan else approved_queries(scope, round_number))
                if self._key(query, state["as_of_utc"]) not in tried
            ]
            if eligible:
                return {
                    "status": "running", "stage": "prepare_search", "search_route": "select",
                    "search_round": round_number, "search_variant_index": 0, "search_page": 1,
                    "search_approved": [item.model_dump(mode="json") for item in eligible],
                    "pending_tool_calls": [], "tool_repair_count": 0, "tool_repair_feedback": None,
                }
        planned = plan or propose_search(scope, self.limits.target)
        coverage = query_counts(planned, self.store.pages(state["run_id"]))
        if coverage["exhausted_queries"] != coverage["approved_queries"]:
            return self._stop(state, "search_coverage_incomplete", incomplete=True)
        return self._stop(state, "approved_scope_exhausted")

    @staticmethod
    def _validate(payload, approved: list[dict]) -> list[dict]:
        if not isinstance(payload, list) or not 1 <= len(payload) <= 2:
            raise ValueError("invalid_count")
        selected = []
        for record in payload:
            proposal = ToolProposal.model_validate(record, strict=True)
            query = SearchQuery.model_validate(proposal.arguments, strict=True).model_dump(mode="json")
            if proposal.name != "search_jobs" or query not in approved or query in selected:
                raise ValueError("invalid_query")
            selected.append(query)
        return selected

    def _select(self, state: ScoutState, payload: dict) -> list[dict]:
        if self.adapters.selector is None:
            return state["search_approved"][:2]
        run_id = state["run_id"]
        operation = f"model:search:{fingerprint(payload)}"
        attempts = self.store.calls(run_id, operation)
        for attempt in attempts:
            if attempt["outcome"] == "ok":
                saved = json.loads(attempt["receipt_json"])["queries"]
                return saved
            if attempt["outcome"] == "error":
                raise ModelError(json.loads(attempt["receipt_json"])["code"])
        if len(attempts) >= 2:
            raise ModelError("selection_attempts_exhausted")
        key = f"{operation}:{len(attempts)}"
        if not self.store.begin_call(run_id, key, "model", self.limits.model_calls):
            raise ModelError("model_budget_exhausted")
        try:
            result = self.adapters.selector(payload)
            selected = self._validate(result.payload, state["search_approved"])
        except (ValueError, ModelError) as error:
            code = "tool_selection_unavailable" if isinstance(error, ModelError) else (
                "invalid_tool_arguments"
            )
            self.store.finish_call(run_id, key, "error", {"code": code})
            raise ModelError(code) from None
        self.store.finish_call(run_id, key, "ok", {
            "queries": selected,
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        })
        return selected

    def select(self, state: ScoutState) -> dict:
        payload = {"approved_queries": state["search_approved"], "round": state["search_round"],
                   "repair_feedback": state["tool_repair_feedback"]}
        try:
            selected = self._select(state, payload)
        except ModelError as error:
            if str(error) == "invalid_tool_arguments" and state["tool_repair_count"] == 0:
                return {
                    "stage": "select_search", "search_route": "select", "tool_repair_count": 1,
                    "tool_repair_feedback": "Choose one or two distinct approved search_jobs queries exactly.",
                }
            return self._stop(state, str(error), failure=True)
        keys = [
            self._key(SearchQuery.model_validate(q), state["as_of_utc"]) for q in selected
        ]
        return {
            "stage": "select_search", "search_route": "fetch",
            "pending_tool_calls": selected,
            "searched_query_keys": state.get("searched_query_keys", []) + keys,
        }

    def _dispatch(self, run_id: str, query: SearchQuery, key: str, page: int) -> dict:
        provider = self.adapters.provider
        saved = self.store.page(run_id, provider.name, key, page)
        if saved is not None:
            return saved
        operation = f"jobs:{key}:{page}"
        attempts = self.store.calls(run_id, operation)
        last_code = "jobs_attempts_exhausted"
        delay = 0.0
        for attempt in attempts:
            if attempt["outcome"] == "error":
                detail = json.loads(attempt["receipt_json"])
                last_code = detail["code"]
                if not detail["retryable"]:
                    raise ProviderError(last_code)
                delay = detail["delay"]
        for index in range(len(attempts), MAX_PAGE_ATTEMPTS):
            call_key = f"{operation}:{index}"
            if delay:
                self.adapters.pause(delay)
            if not self.store.begin_call(
                run_id, call_key, "jobs", self.limits.jobs_calls, query=query.model_dump(mode="json"),
            ):
                raise ProviderError("jobs_budget_exhausted")
            try:
                response = provider.fetch_page(query, page)
            except ProviderError as error:
                last_code = error.code
                delay = error.retry_after if error.retry_after is not None else 2**index + random.uniform(0, 0.25)
                retry = error.transient and 0 <= delay <= MAX_RETRY_DELAY
                self.store.finish_call(run_id, call_key, "error", {
                    "code": last_code, "retryable": retry, "delay": delay if retry else 0,
                })
                if not retry:
                    raise ProviderError(last_code) from None
                continue
            return self.store.save_page(
                run_id, provider.name, key, page, call_key, response, query.model_dump(mode="json"),
            )
        raise ProviderError(last_code)

    def _filter(self, state: ScoutState, query: SearchQuery, receipt: dict) -> None:
        run_id = state["run_id"]
        scope = HiringRequest.model_validate(state["scope"])
        cutoff = parse_date(state["as_of_utc"])
        assert cutoff is not None
        current = set(receipt["posting_ids"])
        rows = self.store.postings(run_id)
        url_owners = set()
        count = 0
        for posting, disposition in rows:
            if disposition == "accepted" or (disposition == "candidate" and posting.posting_id not in current):
                count += 1
                if link := safe_source_url(posting.url):
                    url_owners.add(link)

        changes = []
        for posting, disposition in rows:
            pk = posting.posting_id
            if pk not in current or disposition not in ("candidate", "excluded"):
                continue
            reason = exclude_reason(posting, scope, cutoff, query.days)
            if disposition == "excluded" and (
                reason is not None or not self.store.reconsider_window(run_id, pk)
            ):
                continue
            if reason:
                changes.append((pk, "excluded", reason))
                continue
            link = safe_source_url(posting.url)
            if link and link in url_owners:
                changes.append((pk, "duplicate", "canonical_url"))
            elif not self.review_enabled and count >= self.limits.accepted:
                changes.append((pk, "over_cap", "candidate_cap"))
            else:
                count += 1
                if link:
                    url_owners.add(link)
        if changes:
            self.store.exclude(run_id, changes)

    def _current(self, state: ScoutState) -> tuple[SearchQuery, str, int]:
        query = SearchQuery.model_validate(state["pending_tool_calls"][state["search_variant_index"]])
        return query, self._key(query, state["as_of_utc"]), state["search_page"]

    @staticmethod
    def _record_attempted_round(state: ScoutState) -> dict:
        if "search_rounds_attempted" not in state:
            return {}  # An older checkpoint may have completed unrecorded rounds.
        rounds = state["search_rounds_attempted"]
        return {"search_rounds_attempted": sorted({*rounds, state["search_round"]})}

    def fetch(self, state: ScoutState) -> dict:
        run_id = state["run_id"]
        query, key, cursor = self._current(state)
        # Revalidate the checkpoint against the resolved scope on every page, including retries.
        scope = HiringRequest.model_validate(state["scope"])
        plan = state.get("approved_plan")
        arguments = query.model_dump(mode="json")
        current = state["search_round"]
        boundary = state.get("market_boundary")
        if (boundary and market_boundary(query.location, query.country) != boundary):
            return self._stop(state, "unapproved_tool_arguments", failure=True)
        if (not 0 <= current <= MAX_EXPANSIONS or arguments not in state["search_approved"]
                or (plan and (current >= len(plan["rounds"]) or arguments not in plan["rounds"][current]))
                or query not in approved_queries(scope, current)):
            return self._stop(state, "unapproved_tool_arguments", failure=True)
        if self.store.page(run_id, self.adapters.provider.name, key, cursor) is None:
            if len(self.store.pages(run_id)) >= self.limits.pages:
                return self._stop(state, "page_budget_exhausted", incomplete=True)
            if self.store.usage(run_id)["model_calls"] >= self.limits.model_calls:
                return self._stop(state, "analysis_budget_unavailable", incomplete=True)

        def dispatch(arguments: dict) -> dict:
            if SearchQuery.model_validate(arguments) != query:
                raise ProviderError("unapproved_tool_arguments")
            return self._dispatch(run_id, query, key, cursor)

        try:
            receipt = search_jobs.invoke(
                query.model_dump(mode="json"), config={"configurable": {"scout_search_dispatch": dispatch}},
            )
        except ProviderError as error:
            outcome = self._stop(state, error.code, failure=True)
            if self.store.calls(run_id, f"jobs:{key}:{cursor}"):
                outcome.update(self._record_attempted_round(state))
            return outcome

        self._filter(state, query, receipt)
        tracked = self._record_attempted_round(state)
        if self.review_enabled:
            return {
                "stage": "fetch_page", "search_route": "review",
                "review_page_ids": receipt["posting_ids"],
                **tracked,
            }
        return {**self.advance(state), **tracked}

    def advance(self, state: ScoutState) -> dict:
        run_id, variant = state["run_id"], state["search_variant_index"]
        _, key, cursor = self._current(state)
        receipt = self.store.page(run_id, self.adapters.provider.name, key, cursor)
        if receipt is None:
            raise RuntimeError("The search cursor has no committed page.")
        counts = self.store.dispositions(run_id)
        observed = counts.get("accepted", 0)
        if not self.review_enabled:
            observed += counts.get("candidate", 0)
        plan = state.get("approved_plan")
        target = plan["target_ads"] if plan else self.limits.target
        if observed >= target:
            return self._stop(state, "accepted_target" if self.review_enabled else "candidate_target")
        prior_variant = [
            row for row in self.store.pages(run_id)
            if row["query"] == receipt["query"] and row["page"] < cursor
        ]
        exhausted, invalid = page_status([*prior_variant, receipt])
        incomplete = state.get("search_incomplete", False) or invalid or bool(receipt["invalid_rows"])
        if not exhausted and not invalid and cursor < self.limits.pages_per_variant:
            return {"stage": "fetch_page", "search_route": "fetch", "search_page": cursor + 1,
                    "search_incomplete": incomplete}
        incomplete |= not exhausted
        if variant + 1 < len(state["pending_tool_calls"]):
            return {"stage": "fetch_page", "search_route": "fetch", "search_page": 1,
                    "search_variant_index": variant + 1, "search_incomplete": incomplete}
        return {"stage": "fetch_page", "search_route": "broaden", "search_incomplete": incomplete}

    def broaden(self, state: ScoutState) -> dict:
        # Selection may return a subset. Finish this round before widening.
        return self.prepare(state, first_round=state["search_round"])

    def _stop(
        self, state: ScoutState, reason: str, *, failure: bool = False, incomplete: bool = False,
    ) -> dict:
        run_id = state["run_id"]
        counts = self.store.dispositions(run_id)
        usable = counts.get("accepted", 0)
        if not self.review_enabled:
            usable += counts.get("candidate", 0)
        partial = incomplete or failure or state.get("search_incomplete", False)
        raw_pages = self.store.pages(run_id)
        partial |= any(page["invalid_rows"] for page in raw_pages)
        partial |= bool(counts.get("over_cap", 0))
        analysis_missing = self.review_enabled and bool(
            counts.get("candidate", 0) or counts.get("analysis_incomplete", 0)
        )
        partial |= analysis_missing
        failed = not usable and partial
        error_code = None
        if failed:
            if failure or incomplete:
                error_code = reason
            else:
                error_code = "analysis_incomplete" if analysis_missing else "search_coverage_incomplete"
        return {
            "stage": "search_failed" if failed else "ready_for_analysis",
            "status": "failed" if failed else "ready_for_analysis",
            "search_route": "end", "search_stop_reason": reason, "search_incomplete": partial,
            "provider_fatal": failure and not reason.startswith(("model_", "tool_", "invalid_tool")),
            "error_code": error_code,
            "fetched_rows": sum(row["returned_rows"] for row in raw_pages),
        }


def fixture_select(payload: dict) -> ModelResult:
    return ModelResult([
        {"name": "search_jobs", "arguments": query} for query in payload["approved_queries"][:2]
    ])
