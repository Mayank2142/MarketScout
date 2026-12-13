"""Read-only decision memos. Participants and differences always follow selection order."""

from itertools import combinations
from typing import Literal
from urllib.parse import quote
from uuid import UUID

from pydantic import Field, model_validator

from .compare import Comparison, compare_briefs
from .contracts import Contract, HiringRequest, MarketBrief, PayBenchmark, PublishedBrief
from .render import escape_markdown
from .run_journal import Source


class Participant(Contract):
    source: Source
    id: UUID


class DecisionRequest(Contract):
    markets: list[Participant] = Field(min_length=2, max_length=3)
    question: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=4000)

    @model_validator(mode="after")
    def distinct(self):
        if len({(m.source, m.id) for m in self.markets}) != len(self.markets):
            raise ValueError("Select distinct markets")
        return self


class Citation(Contract):
    label: str
    path: str
    digest: str


class Market(Contract):
    scope: HiringRequest
    source: Source
    provider: str
    as_of_utc: str
    coverage: str
    status: Literal["complete", "partial"]
    reviewed: int
    pay: PayBenchmark
    currency: str | None
    median: float | None
    disclosure: float | None
    disclosed: int | None
    skills: list[str]
    windows: list[int]
    conclusion: str
    uncertainties: list[str]
    evidence: list[Citation]


class Pair(Contract):
    left: int
    right: int
    result: Comparison
    pay_label: str
    disclosure_label: str


class Decision(Contract):
    question: str
    markets: list[Market]
    pairs: list[Pair]
    follow_up: str
    notes: str


def _snapshot(ref: Participant, brief: PublishedBrief) -> Market:
    notes, pay = brief.run_notes, brief.pay_benchmark
    by_id = {f.id: f for f in brief.insights}
    median, disclosure = by_id.get("pay_median"), by_id.get("pay_disclosure")
    band = brief.recommendations.salary_band
    links = []
    for ident in ["observed_postings", "pay_disclosure", "pay_median",
                  *brief.recommendations.skill_finding_ids]:
        finding = by_id.get(ident)
        if finding and finding.reference:
            links.append(Citation(
                label=finding.statement, digest=finding.reference.content_digest,
                path=(f"/runs/{ref.source}/{ref.id}?finding={quote(ident, safe='')}"
                      f"&digest={finding.reference.content_digest}"),
            ))
    concerns = list(notes.limitations)
    if pay.status == "insufficient":
        concerns.insert(0, "Insufficient sample. No market pay estimate is available.")
    elif pay.status == "directional":
        concerns.insert(0, "Directional pay only. Do not compare medians.")
    if brief.status == "partial":
        concerns.insert(0, "Search or review coverage was incomplete.")
    coverage = notes.search_coverage
    return Market(
        scope=brief.scope, source=ref.source, provider=notes.provider, as_of_utc=notes.as_of_utc,
        coverage=(coverage.stop_label if coverage else None) or notes.search_stop_reason or "Unavailable",
        status=brief.status, reviewed=notes.analysed_ads, pay=pay,
        currency=band.currency if band else brief.scope.currency,
        median=median.value if median and band else None,
        disclosure=disclosure.value if disclosure else None, disclosed=disclosure.support_count if disclosure else None,
        skills=brief.recommendations.skills, windows=sorted({s["query"]["days"] for s in notes.searches}),
        conclusion=brief.summary, uncertainties=concerns, evidence=links,
    )


def _signed(value: float, unit: str) -> str:
    sign = "+" if value > 0 else "-" if value < 0 else ""
    return f"{sign}{abs(value):,.8f}".rstrip("0").rstrip(".") + " " + unit


def decide(body: DecisionRequest, reports: list[MarketBrief], published: list[PublishedBrief]) -> Decision:
    markets = [_snapshot(ref, brief) for ref, brief in zip(body.markets, published, strict=True)]
    pairs = []
    for i, j in combinations(range(len(markets)), 2):
        result = compare_briefs(reports[i], reports[j], same_source=markets[i].source == markets[j].source)
        pay, disclosure = result.median_difference, result.disclosure_difference
        pairs.append(Pair(
            left=i, right=j, result=result,
            pay_label="Unavailable" if pay is None else _signed(pay, f"{markets[j].currency} per year"),
            disclosure_label="Unavailable" if disclosure is None else _signed(disclosure * 100, "percentage points"),
        ))
    follow = (
        "Align roles, windows and capture dates, exhaust each scope and collect more verified base pay before "
        "comparing blocked markets." if any(p.result.median_difference is None for p in pairs) else
        "Check employer concentration and repeat the matched searches before setting a salary band."
    )
    return Decision(
        question=body.question.strip() or "Which saved markets support a hiring comparison?",
        markets=markets, pairs=pairs, follow_up=follow, notes=body.notes.strip(),
    )


def decision_markdown(memo: Decision) -> str:
    esc = escape_markdown
    lines = ["# Decision memo", "", esc(memo.question), "",
             "Observed postings are not unique openings or a measure of candidate supply.",
             "Evidence links open in the originating workspace with account access."]
    for i, market in enumerate(memo.markets, 1):
        scope, pay = market.scope, market.pay
        label = "Insufficient sample" if market.median is None else (
            f"{esc(market.currency)} {market.median:,.2f} per year ({pay.status})"
        )
        lines.extend([
            "", f"## {i}. {esc(scope.role)} · {esc(scope.location)}", "",
            (f"{esc(scope.country)} · {esc(scope.seniority or 'Any seniority')} · "
            f"{esc(scope.work_mode or 'Any work mode')} · Windows (days) {esc(', '.join(map(str, market.windows)))}"),
            f"Observed {esc(market.as_of_utc)} · {market.source} · {esc(market.provider)} · {market.status}",
            f"Search stopped — {esc(market.coverage)}. Reviewed {market.reviewed} postings.",
            "", esc(market.conclusion), "",
            f"- Median annual pay — {label}. Comparable {pay.observations} of {pay.eligible}.",
            (f"- Verified disclosures — {market.disclosed if market.disclosed is not None else 'Unknown'} "
            f"of {pay.eligible}."),
            f"- Requested skills — {esc(', '.join(market.skills) or 'None verified')}",
        ])
        if market.provider == "Adzuna":
            lines.append("- Source — [The Adzuna API](https://www.adzuna.co.uk/)")
        lines.extend(f"- Uncertainty — {esc(note)}" for note in market.uncertainties)
        lines.extend(f"- [{esc(link.label)}]({link.path})" for link in market.evidence)
    lines.extend(["", "## Comparable differences", ""])
    for pair in memo.pairs:
        result = pair.result
        lines.extend([f"### Market {pair.right + 1} minus market {pair.left + 1}", ""])
        for prefix, reasons in (("Both", result.blockers), ("Pay", result.pay_blockers),
                                ("Disclosure", result.disclosure_blockers)):
            lines.extend(f"- {prefix} — {esc(reason)}" for reason in reasons)
        lines.extend([f"- Median annual pay — {pair.pay_label}", f"- Pay disclosure — {pair.disclosure_label}", ""])
    lines.extend(["## Recommended follow-up", "", memo.follow_up, "", "## Human notes", "",
                  esc(memo.notes) or "None", ""])
    return "\n".join(lines)
