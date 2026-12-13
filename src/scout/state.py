from operator import add
from typing import Annotated, Literal, TypedDict

from pydantic import Field

from .contracts import (
    ConstraintStatus,
    Contract,
    CurrencySource,
    EditPlanScope,
    HiringRequest,
    SearchPlan,
)

RunStatus = Literal[
    "running", "waiting_input", "needs_input", "cancelled", "ready_to_search",
    "ready_for_analysis", "failed", "complete", "partial",
]


class Question(Contract):
    id: str
    text: str


class AnsweredExchange(TypedDict):
    fields: dict[str, str]
    interrupt_id: str
    answers: dict[str, str]
    questions: list[dict[str, str]]


class ResumeInput(Contract):
    interrupt_id: str = Field(min_length=1)
    answers: dict[str, str] = Field(default_factory=dict)
    cancel: bool = False
    approved_plan: SearchPlan | None = None
    revised_request: str | None = None
    edited_scope: EditPlanScope | None = None


class PendingScopeRevision(TypedDict):
    before: dict
    edit: dict | None
    currency_source: CurrencySource | None


class RunProgress(Contract):
    run_id: str
    stage: str
    search_round: int | None = None
    pages: int = 0
    reviewed_ads: int = 0
    accepted_ads: int = 0


class RunSnapshot(Contract):
    run_id: str
    status: RunStatus
    stage: str
    clarification_round: int = 0
    scope: HiringRequest | None = None
    pending_questions: list[Question] = Field(default_factory=list)
    pending_plan: SearchPlan | None = None
    unresolved_questions: list[str] = Field(default_factory=list)
    interrupt_id: str | None = None
    as_of_utc: str | None = None
    error_code: str | None = None
    progress_counts: dict[str, int] = Field(default_factory=dict)
    search_stop_reason: str | None = None
    search_incomplete: bool = False
    brief_available: bool = False


def merge_exchanges(
    existing: list[AnsweredExchange], updates: list[AnsweredExchange],
) -> list[AnsweredExchange]:
    by_id = {item["interrupt_id"]: item for item in existing}
    for item in updates:
        by_id.setdefault(item["interrupt_id"], item)
    return list(by_id.values())


class ScoutState(TypedDict, total=False):
    run_id: str
    raw_request: str
    scope: dict | None
    preferred_currency: str | None
    currency_source: CurrencySource | None
    status: RunStatus
    stage: str
    clarification_round: int
    question_candidates: list[str]
    question_fields: dict[str, str]
    market_boundary: dict[str, str | None] | None
    filter_sources: dict[str, str]
    constraint_status: dict[str, ConstraintStatus]
    filter_adjustments: dict[str, str]
    filter_evidence: dict[str, str]
    questions: list[dict[str, str]]
    resume_payload: dict | None
    exchanges: Annotated[list[AnsweredExchange], merge_exchanges]
    scope_exchange_start: int
    pending_scope_revision: PendingScopeRevision | None
    scope_revisions: list[dict]
    review_search_plan: bool
    proposed_plan: dict | None
    approved_plan: dict | None
    as_of_utc: str
    error_code: str | None
    search_round: int
    search_rounds_attempted: list[int]
    pending_tool_calls: list[dict]
    tool_repair_count: int
    tool_repair_feedback: str | None
    provider_fatal: bool
    fetched_rows: int
    search_approved: list[dict]
    searched_query_keys: list[str]
    search_variant_index: int
    search_page: int
    search_route: str
    search_stop_reason: str | None
    search_incomplete: bool
    review_page_ids: list[str]
    review_workers: int
    review_groups: list[list[str]]
    review_has_more: bool
    review_accepted_before: int
    review_results: Annotated[list[dict[str, dict]], add]
