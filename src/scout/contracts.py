from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


ConstraintStatus = Literal["absent", "resolved", "ambiguous", "conflicting", "unsupported"]
WorkMode = Literal["remote", "onsite", "hybrid"]


class HiringRequest(Contract):
    role: str
    location: str
    country: str
    seniority: str | None = None
    work_mode: WorkMode | None = None
    currency: str | None = None
    days: int | None = Field(default=None, ge=1, le=90)


class Intake(Contract):
    scope: HiringRequest | None = None
    questions: list[str] = Field(default_factory=list, max_length=3)


class SearchQuery(Contract):
    country: str
    title: str
    location: str
    days: int = Field(ge=1, le=90)


class SearchPlan(Contract):
    scope: HiringRequest
    target_ads: int = Field(gt=0)
    rounds: list[list[SearchQuery]] = Field(min_length=1)

    @model_validator(mode="after")
    def initial_query_present(self):
        if not self.rounds[0]:
            raise ValueError("The search plan requires an initial query.")
        return self

    @property
    def alternate_titles(self) -> set[str]:
        return {query.title for queries in self.rounds for query in queries} - {self.scope.role}

    @property
    def initial_days(self) -> int:
        return self.rounds[0][0].days


class ApprovePlan(Contract):
    action: Literal["approve"]
    target_ads: int | None = Field(default=None, strict=True, gt=0)
    alternate_titles: list[str] | None = None
    allow_window_expansion: StrictBool = True

    def apply(self, proposal: SearchPlan) -> SearchPlan:
        target = self.target_ads if self.target_ads is not None else proposal.target_ads
        titles = self.alternate_titles
        if target > proposal.target_ads or (
            titles is not None
            and (len(titles) != len(set(titles)) or not set(titles) <= proposal.alternate_titles)
        ):
            raise ValueError("invalid_search_plan")
        allowed = proposal.alternate_titles if titles is None else set(titles)
        allowed.add(proposal.scope.role)
        return SearchPlan(
            scope=proposal.scope, target_ads=target,
            rounds=[
                [query for query in queries if query.title in allowed
                 and (self.allow_window_expansion or query.days <= proposal.initial_days)]
                for queries in proposal.rounds
            ],
        )


class RevisePlanScope(Contract):
    action: Literal["revise_scope"]
    request: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


_SCOPE_FIELD = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class EditPlanScope(Contract):
    action: Literal["edit_scope"]
    role: _SCOPE_FIELD | None = None
    location: _SCOPE_FIELD | None = None

    @model_validator(mode="after")
    def has_edit(self):
        if self.role is None and self.location is None:
            raise ValueError("A role or location edit is required.")
        return self


PlanDecision = Annotated[ApprovePlan | EditPlanScope | RevisePlanScope, Field(discriminator="action")]
CurrencySource = Literal["request", "preference"]


class SearchPlanReview(Contract):
    proposed: SearchPlan
    approved: SearchPlan


class ScopeRevision(Contract):
    before: HiringRequest
    after: HiringRequest
    after_clarifications: int = Field(ge=0)


class ToolProposal(Contract):
    name: str
    arguments: dict


class Posting(Contract):
    posting_id: str
    source_id: str
    title: str
    description: str = ""
    locations: list[str] = Field(default_factory=list)
    location_area: list[str] = Field(default_factory=list)
    location_display: str | None = None
    employer: str | None = None
    posted_at: str | None = None
    contract_time: str | None = None
    url: str | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_predicted: bool | None = None
    salary_currency: str | None = None
    salary_period: Literal["annual", "monthly", "hourly"] | None = None


class ProviderPage(Contract):
    postings: list[Posting]
    total: int | None = Field(default=None, ge=0)
    invalid_rows: int = Field(default=0, ge=0)
    exhausted: bool = False
    returned_rows: int = Field(default=0, ge=0)


class SkillMention(Contract):
    label: str
    quote: str
    requirement: Literal["required", "preferred", "mentioned"] = "mentioned"


class Extraction(Contract):
    posting_id: str
    relevant: bool
    skills: list[SkillMention] = Field(default_factory=list)
    pay_quote: str | None = None


class ExtractionBatch(Contract):
    records: list[Extraction]


class Narrative(Contract):
    finding_ids: list[str] = Field(default_factory=list, max_length=5)
    emphasis: Literal["market", "pay", "skills"] = "market"


class Translation(Contract):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]


class QuestionSelection(Contract):
    finding_ids: list[str] = Field(max_length=3)
    insufficient_evidence: bool
    market_quotes: list[str] = Field(
        default_factory=list, max_length=6,
        description="Copy named places from the question exactly. Use [] if the question names no place.",
    )


Confidence = Literal["High", "Medium", "Low"]


class ClaimReference(Contract):
    source: Literal["fixture", "live"]
    run_id: str
    finding_id: str
    posting_id: str | None = None
    formula_version: str
    content_digest: str = Field(pattern=r"^[a-f0-9]{64}$")


class Finding(Contract):
    id: str
    statement: str
    confidence: Confidence
    support_count: int = Field(ge=0)
    denominator: int = Field(ge=0)
    posting_ids: list[str]
    value: float | int | None
    unit: str
    window: str
    caveat: str | None = None
    formula_version: str = "unknown"
    reference: ClaimReference | None = None


class PayBand(Contract):
    low: float
    high: float
    currency: str
    period: Literal["annual"] = "annual"
    observations: int


class PayBenchmark(Contract):
    status: Literal["insufficient", "directional", "supported"]
    observations: int
    eligible: int


class Recommendations(Contract):
    title: str
    salary_band: PayBand | None = None
    salary_note: str
    skills: list[str]
    version: Literal["v1", "v2"] = "v1"
    title_finding_id: str | None = None
    skill_finding_ids: list[str] = Field(default_factory=list)
    skills_note: str | None = None


class Outlook(Contract):
    label: Literal["Favourable", "Competitive", "Hard to fill"]
    assessed: bool
    confidence: Confidence
    reason: str
    rule_version: str = "demand-pressure-v1"
    inputs: dict
    qualification: str | None = None


class Exchange(Contract):
    interrupt_id: str
    questions: list[str]
    answers: list[str]


class AdzunaAttribution(Contract):
    label: Literal["The Adzuna API"] = "The Adzuna API"
    url: Literal["https://www.adzuna.co.uk/"] = "https://www.adzuna.co.uk/"


class SearchCoverage(Contract):
    target_ads: int | None = Field(default=None, gt=0)
    expansion_rounds: int | None = Field(default=None, ge=0)
    initial_window_days: int = Field(gt=0)
    widest_retrieved_window_days: int | None = Field(default=None, gt=0)
    stop_label: str | None = None
    shortfall: str | None = None


class RunVersions(Contract):
    """Unrecorded versions in older reports are never filled from current settings."""

    execution_mode: Literal["local", "gemini", "openai", "fixture"] | None = None
    model: str | None = None
    catalog: str = "unknown"
    normalization: str = "unknown"
    data_policy: str = "unknown"
    formula: str = "unknown"
    prompts: dict[str, str] | None = None
    unknown_before_resume: list[str] = Field(default_factory=list)


class ReportRevision(Contract):
    run_id: str
    number: int = Field(gt=0)
    parent: int = Field(ge=0)
    rules_version: str
    verified_utc: str


class RunNotes(Contract):
    revision: ReportRevision | None = None
    archive_notice: str | None = None
    versions: RunVersions = Field(default_factory=RunVersions)
    provider: str
    as_of_utc: str
    retrieved_pages: int
    accepted_ads: int
    analysed_ads: int
    counts: dict[str, int]
    searches: list[dict]
    exchanges: list[Exchange]
    limitations: list[str]
    usage: dict[str, int]
    fixture: bool = False
    search_stop_reason: str | None = None
    source_attribution: AdzunaAttribution | None = None
    search_coverage: SearchCoverage | None = None
    search_plan: SearchPlanReview | None = None
    scope_revisions: list[ScopeRevision] = Field(default_factory=list)
    currency_source: CurrencySource | None = None
    filter_sources: dict[str, str] = Field(default_factory=dict)
    constraint_status: dict[str, ConstraintStatus] = Field(default_factory=dict, exclude_if=lambda v: not v)
    filter_adjustments: dict[str, str] = Field(default_factory=dict, exclude_if=lambda v: not v)
    filter_evidence: dict[str, str] = Field(default_factory=dict, exclude_if=lambda value: not value)


class MarketBrief(Contract):
    schema_version: Literal["1"] = "1"
    run_id: str
    status: Literal["complete", "partial"]
    scope: HiringRequest
    summary: str
    insights: list[Finding]
    recommendations: Recommendations
    hiring_outlook: Outlook
    run_notes: RunNotes
    pay_benchmark: PayBenchmark | None = None


class PublishedBrief(MarketBrief):
    pay_benchmark: PayBenchmark
