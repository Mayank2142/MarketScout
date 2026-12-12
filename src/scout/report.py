"""Compose a validated brief from committed evidence, with no model-written figures."""

from .adzuna import Adzuna
from .contracts import AdzunaAttribution, Exchange, HiringRequest, MarketBrief, PayBand, RunNotes
from .evidence import EvidenceStore
from .grounding import parse_date
from .metrics import analyse_market
from .state import ScoutState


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
        if incomplete and not rows:
            # The routing layer also enforces this invariant before entering composition.
            return {"status": "failed", "stage": "report_blocked", "error_code": "analysis_incomplete"}
        window = max((page["query"]["days"] for page in pages), default=scope.days or 30)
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
            limitations.append("Retrieval or review coverage was incomplete.")
        if counts.get("analysis_incomplete"):
            limitations.append("Postings without validated review were excluded from the findings.")
        if counts.get("over_cap"):
            limitations.append("The accepted-posting cap limited the included evidence.")
        if any(page["invalid_rows"] for page in pages):
            limitations.append("Malformed provider rows were omitted.")
        if window != (scope.days or 30):
            limitations.append("The approved search window was broadened with the original geography preserved.")
        if len(rows) < 15:
            limitations.append("This small observed sample supports directional conclusions.")
        manifest = self.store.manifest(run_id)
        provider = manifest.get("provider", "Jobs provider")
        status = "partial" if incomplete else "complete"
        brief = MarketBrief(
            run_id=run_id,
            status=status,
            scope=scope,
            summary=brief_summary(scope, len(rows), market.recommendations.salary_band, incomplete),
            insights=market.findings,
            recommendations=market.recommendations,
            hiring_outlook=market.outlook,
            run_notes=RunNotes(
                provider=provider, as_of_utc=state["as_of_utc"],
                retrieved_pages=len(pages), accepted_ads=len(rows),
                analysed_ads=self.store.reviewed_count(run_id), searches=search_receipts(pages),
                exchanges=exchanges,
                counts={
                    "fetched_unique": sum(
                        value for key, value in counts.items() if not key.startswith("reason:")
                    ),
                    "reviewed": self.store.reviewed_count(run_id),
                    "accepted": len(rows),
                    "scope_excluded": counts.get("excluded", 0) - counts.get("reason:role_irrelevant", 0),
                    "relevance_excluded": counts.get("reason:role_irrelevant", 0),
                    "unreviewed": counts.get("analysis_incomplete", 0) + counts.get("candidate", 0),
                    "over_cap": counts.get("over_cap", 0),
                    "duplicate_url_ads": counts.get("duplicate", 0),
                    "duplicate_source_rows": sum(page["repeated_source_ids"] for page in pages),
                    "invalid_provider_rows": sum(page["invalid_rows"] for page in pages),
                    **market.counts,
                },
                limitations=limitations, usage=self.store.usage(run_id), fixture=self.fixture,
                search_stop_reason=state.get("search_stop_reason"),
                source_attribution=(
                    AdzunaAttribution() if provider == Adzuna.name and not self.fixture else None
                ),
            ),
        )
        self.store.save_brief(brief)
        return {"status": status, "stage": "brief_saved"}


def brief_summary(scope: HiringRequest, count: int, band: PayBand | None, incomplete: bool) -> str:
    first = (
        f"The search observed {count} relevant unique postings for {scope.role} in {scope.location}."
        if count else f"The completed search observed zero relevant postings for {scope.role} in {scope.location}."
    )
    second = (
        f"The middle half of comparable advertised pay was {band.currency} "
        f"{band.low:,.0f} to {band.high:,.0f} per year."
        if band else "The observed postings did not support a suggested salary range."
    )
    return " ".join([first, second, *(["Retrieval or review coverage was incomplete."] if incomplete else [])])
