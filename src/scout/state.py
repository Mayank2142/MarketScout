from typing import Annotated, Literal, TypedDict

from pydantic import Field

from .contracts import Contract, HiringRequest

RunStatus = Literal[
    "running", "waiting_input", "needs_input", "cancelled", "ready_to_search",
    "ready_for_analysis", "failed", "complete", "partial",
]


class Question(Contract):
    id: str
    text: str


class AnsweredExchange(TypedDict):
    interrupt_id: str
    answers: dict[str, str]
    questions: list[dict[str, str]]


class ResumeInput(Contract):
    interrupt_id: str = Field(min_length=1)
    answers: dict[str, str] = Field(default_factory=dict)
    cancel: bool = False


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
    status: RunStatus
    stage: str
    clarification_round: int
    question_candidates: list[str]
    questions: list[dict[str, str]]
    resume_payload: dict | None
    exchanges: Annotated[list[AnsweredExchange], merge_exchanges]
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
