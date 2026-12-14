"""Compose a validated brief from committed evidence, with no model-written figures."""

from .adzuna import Adzuna
from .config import OPENAI_ADAPTER
from .contracts import (
    AdzunaAttribution,
    Exchange,
    Finding,
    HiringRequest,
    MarketBrief,
    PayBand,
    RunNotes,
    RunVersions,
    SearchCoverage,
    SearchPlanReview,
)
from .duplicates import review_pairs
from .evidence import EvidenceStore
from .grounding import exclude_reason, normalized, parse_date
from .metrics import analyse_market
from .salary import MIN_PAY_OBSERVATIONS
from .search import DEFAULT_SEARCH_WINDOW_DAYS, propose_search, query_counts
from .state import ScoutState

_STOP_LABELS = {
    "approved_scope_exhausted": "The approved search scope was exhausted",
    "search_coverage_incomplete": "Some approved queries could not be fully retrieved",
    "accepted_target": "The relevant-posting target was reached",
    "candidate_target": "The candidate target was reached",
    "page_budget_exhausted": "The page limit was reached",
    "analysis_budget_unavailable": "The review allowance was reached",
    "jobs_budget_exhausted": "The jobs call allowance was reached",
    "model_budget_exhausted": "The model call allowance was reached",
    "jobs_rate_limited": "The jobs provider rate-limited the search",
    "jobs_timeout": "The jobs provider timed out",
    "jobs_unavailable": "The jobs provider became unavailable",
    "jobs_transport_error": "The connection to the jobs provider failed",
    "jobs_credentials": "The jobs provider rejected the configured credentials",
    "jobs_bad_response": "The jobs provider returned an error response",
    "jobs_invalid_payload": "The jobs provider returned an invalid response",
    "tool_selection_unavailable": "Query selection became unavailable",
}


def search_coverage(
    scope: HiringRequest, notes: RunNotes, manifest: dict, *, rounds: list[int] | None = None,
) -> SearchCoverage:
    initial = scope.days or DEFAULT_SEARCH_WINDOW_DAYS
    queries = [entry["query"] for entry in notes.searches]
    limit = notes.search_plan.approved.target_ads if notes.search_plan else manifest.get("limits", {}).get("target")
    target = limit if type(limit) is int and limit > 0 else None
    widest = max((query["days"] for query in queries), default=None)
    expansions = sum(number > 0 for number in rounds) if rounds is not None else None
    if (
        expansions is None and manifest.get("search_version") == "v1" and queries
        and notes.usage.get("jobs_calls") == len(queries)
        and all(query["days"] == initial and normalized(query["title"]) == normalized(scope.role)
                for query in queries)
    ):
        # All recorded calls returned one page for the original query. Widening never reuses it.
        expansions = 0
    reason = notes.search_stop_reason
    stop = _STOP_LABELS.get(reason, reason.replace("_", " ").capitalize()) if reason else None
    shortfall = None
    if target is not None and notes.accepted_ads < target:
        shortfall = f"The search found {notes.accepted_ads} of {target} targeted relevant postings."
        if stop:
            shortfall += f" {stop}."
    return SearchCoverage(
        target_ads=target, expansion_rounds=expansions, initial_window_days=initial,
        widest_retrieved_window_days=widest, stop_label=stop, shortfall=shortfall,
    )


def search_receipts(pages: list[dict]) -> list[dict]:
    return [
        {
            "query": page["query"], "page": page["page"],
            "returned_rows": page["returned_rows"], "provider_total": page["provider_total"],
            "invalid_rows": page["invalid_rows"], "duplicate_source_rows": page["repeated_source_ids"],
            "retrieved_utc": page["retrieved_utc"],
        }
        for page in pages
    ]


class ReportWorkflow:
    def __init__(self, store: EvidenceStore, *, fixture: bool):
        self.store = store
        self.fixture = fixture

    def compose(self, state: ScoutState) -> dict:
        run_id = state["run_id"]
        saved = self.store.brief(run_id)
        if saved is not None:
            return {"status": saved.status, "stage": "brief_saved"}
        scope = HiringRequest.model_validate(state["scope"])
        at = parse_date(state["as_of_utc"])
        assert at is not None
        pages = self.store.pages(run_id)
        rows = self.store.accepted(run_id)
        counts = self.store.dispositions(run_id)
        incomplete = state.get("search_incomplete", False) or bool(
            counts.get("analysis_incomplete") or counts.get("candidate") or counts.get("over_cap")
        )
        flagged = sum(1 for _ in review_pairs(self.store.postings(run_id), pages)) if not self.fixture else 0
        incomplete |= flagged > 0
        if incomplete and not rows:
            # The routing layer also enforces this invariant before entering composition.
            return {"status": "failed", "stage": "report_blocked", "error_code": "analysis_incomplete"}
        initial = scope.days or DEFAULT_SEARCH_WINDOW_DAYS
        window = max((page["query"]["days"] for page in pages), default=initial)
        # An interrupted search can reload accepted rows. Never silently drop a row
        # from the aggregate while retaining it in the underlying evidence index.
        if any(exclude_reason(posting, scope, at, window) for posting, _ in rows):
            return {"status": "failed", "stage": "report_blocked", "error_code": "analysis_incomplete"}
        market = analyse_market(scope, rows, at=at, window_days=window, incomplete=incomplete)
        exchanges = [
            Exchange(
                interrupt_id=item["interrupt_id"],
                questions=[question["text"] for question in item["questions"]],
                answers=[item["answers"][question["id"]] for question in item["questions"]],
            )
            for item in state.get("exchanges", [])
        ]

        limitations = list(market.limitations)
        if self.fixture:
            limitations.insert(0, "Synthetic fixture data is used for this run.")
        if incomplete:
            if flagged:
                limitations.append(f"{flagged} posting pairs require duplicate or pay review. "
                                   "Distinct IDs with similar text remain separate. The first observation "
                                   "is used for a repeated ID or verified URL. Treat figures as directional.")
            if state.get("search_incomplete") or not flagged:
                limitations.append("Retrieval or review coverage was incomplete.")
        if counts.get("analysis_incomplete"):
            limitations.append("Postings without validated review were excluded from the findings.")
        if counts.get("over_cap"):
            limitations.append("The accepted-posting cap limited the included evidence.")
        if any(page["invalid_rows"] for page in pages):
            limitations.append("Malformed provider rows were omitted.")
        mode_counts = {}
        if scope.work_mode:
            mismatches = counts.get("reason:work_mode_mismatch", 0)
            unverified = counts.get("reason:work_mode_unverified", 0)
            region_unverified = counts.get("reason:work_mode_region_unverified", 0)
            mode_counts = {
                "work_mode_mismatch": mismatches, "work_mode_unverified": unverified,
                "work_mode_region_unverified": region_unverified,
            }
            if mismatches or unverified or region_unverified:
                limitations.append(
                    f"The {scope.work_mode} filter excluded {mismatches} postings with a different arrangement "
                    f"and {unverified + region_unverified} with unverified arrangement or remote eligibility."
                )
        if window != initial:
            limitations.append("The approved search window was broadened with the original geography preserved.")
        if len(rows) < 15:
            limitations.append("This small observed sample supports directional conclusions.")
        manifest = self.store.manifest(run_id)
        plan = (SearchPlanReview(proposed=state["proposed_plan"], approved=state["approved_plan"])
                if state.get("approved_plan") else None)
        approved = plan.approved if plan else propose_search(scope, manifest["limits"]["target"])
        coverage_counts = query_counts(approved, pages)
        if len(rows) < approved.target_ads:
            if not approved.alternate_titles:
                if plan and plan.proposed.alternate_titles:
                    limitations.append("Title expansion was removed during plan approval.")
                else:
                    limitations.append("No verified alternative title was available for this occupation.")
            if scope.days:
                limitations.append(f"The requested {scope.days}-day limit prevented date expansion.")
            elif not any(q.days > initial for group in approved.rounds for q in group):
                limitations.append("The approved search plan did not permit a wider date window.")
        geography_counts = {
            reason: counts.get(f"reason:{reason}", 0)
            for reason in ("location_unverified", "location_mismatch")
        }
        if any(geography_counts.values()):
            limitations.append(
                f"Excluded {geography_counts['location_mismatch']} postings outside the requested market "
                f"and {geography_counts['location_unverified']} with unverified locations."
            )
        provider = manifest.get("provider", "Jobs provider")
        if manifest.get("analysis_version") == "local-title-v1":
            limitations.append("Live Adzuna results. Local rules selected title variants and matched titles, "
                               "skills and pay. No language model reviewed these postings.")
        status = "partial" if incomplete else "complete"
        brief = MarketBrief(
            run_id=run_id,
            status=status,
            scope=scope,
            summary=brief_summary(scope, len(rows), market.recommendations.salary_band, incomplete,
                                  findings=market.findings),
            insights=market.findings,
            recommendations=market.recommendations,
            hiring_outlook=market.outlook,
            run_notes=RunNotes(
                versions=RunVersions(
                    execution_mode=("fixture" if self.fixture else "local"
                                    if manifest.get("analysis_version") == "local-title-v1" else "gemini"
                                    if manifest.get("model_config", {}).get("adapter") == "gemini-generateContent-v1"
                                    else "openai" if manifest.get("model_config", {}).get("adapter") == OPENAI_ADAPTER
                                    else None),
                    model=manifest.get("model") if not self.fixture else None,
                    catalog=manifest.get("catalog_version", "unknown"),
                    normalization=manifest.get("normalization_version", "unknown"),
                    data_policy=manifest.get("policy_version", "unknown"),
                    formula=manifest.get("formula_version", "unknown"),
                    prompts=manifest.get("prompt_versions"),
                    unknown_before_resume=manifest.get("unknown_before_resume", []),
                ),
                provider=provider, as_of_utc=state["as_of_utc"],
                retrieved_pages=len(pages), accepted_ads=len(rows),
                analysed_ads=self.store.reviewed_count(run_id), searches=search_receipts(pages),
                exchanges=exchanges,
                counts={
                    "fetched_unique": sum(
                        value for key, value in counts.items() if not key.startswith("reason:")
                    ),
                    "reviewed": self.store.reviewed_count(run_id),
                    "model_selections": sum(row["outcome"] == "ok"
                                            for row in self.store.calls(run_id, "model:search")),
                    "model_review_calls_ok": sum(row["outcome"] == "ok"
                                                 for row in self.store.calls(run_id, "model:review")),
                    "accepted": len(rows),
                    "scope_excluded": counts.get("excluded", 0) - counts.get("reason:role_irrelevant", 0),
                    "relevance_excluded": counts.get("reason:role_irrelevant", 0),
                    "unreviewed": counts.get("analysis_incomplete", 0) + counts.get("candidate", 0),
                    "over_cap": counts.get("over_cap", 0),
                    "duplicate_url_ads": counts.get("duplicate", 0),
                    "duplicate_source_rows": sum(page["repeated_source_ids"] for page in pages),
                    "pairs_for_review": flagged,
                    "invalid_provider_rows": sum(page["invalid_rows"] for page in pages),
                    **coverage_counts,
                    **geography_counts,
                    **mode_counts,
                    **market.counts,
                },
                limitations=limitations, usage=self.store.usage(run_id), fixture=self.fixture,
                search_plan=plan,
                scope_revisions=state.get("scope_revisions", []),
                currency_source=state.get("currency_source"),
                filter_sources=state.get("filter_sources", {}),
                constraint_status=state.get("constraint_status", {}),
                filter_adjustments=state.get("filter_adjustments", {}),
                filter_evidence=state.get("filter_evidence", {}),
                search_stop_reason=state.get("search_stop_reason"),
                source_attribution=(
                    AdzunaAttribution() if provider == Adzuna.name and not self.fixture else None
                ),
            ),
        )
        brief.run_notes.search_coverage = search_coverage(
            scope, brief.run_notes, manifest, rounds=state.get("search_rounds_attempted"),
        )
        self.store.save_brief(brief)
        return {"status": status, "stage": "brief_saved"}


def brief_summary(
    scope: HiringRequest, count: int, band: PayBand | None, incomplete: bool, *, directional: bool = False,
    findings: list[Finding] | None = None,
) -> str:
    first = (
        f"The search observed {count} relevant unique postings for {scope.role} in {scope.location}."
        if count else f"The completed search observed zero relevant postings for {scope.role} in {scope.location}."
    )
    index = {item.id: item for item in findings or []}
    recent = index.get("recent_7d")
    if recent and recent.denominator:
        first = (first[:-1] + f", with {recent.support_count} of {recent.denominator} dated postings "
                 "appearing in the last seven days.")
    qualifier = " (directional estimate)" if directional else ""
    second = (
        f"The middle half of comparable advertised pay was {band.currency} "
        f"{band.low:,.0f} to {band.high:,.0f} per year{qualifier}."
        if band else "The observed postings did not support a suggested salary range."
    )
    if count and "pay_disclosure" in index and "pay_median" in index:
        disclosed = index["pay_disclosure"].support_count
        comparable = index["pay_median"].support_count
        coverage = f"{disclosed} of {count} postings disclosed pay and {comparable} supported annual comparison"
        second = (f"{coverage}, with the middle half at {band.currency} {band.low:,.0f} to "
                  f"{band.high:,.0f} per year{qualifier}." if band else
                  f"{coverage}, too few for a reliable salary range." if comparable < MIN_PAY_OBSERVATIONS else
                  f"{coverage}, but the pay evidence could not be reconciled.")
    return " ".join([first, second, *(["Retrieval or review coverage was incomplete."] if incomplete else [])])
