"""Compare two observed samples using the same rules for the UI and market study."""

from math import isclose

from .contracts import Contract, MarketBrief
from .grounding import normalized, parse_date
from .policy import check_report
from .render import publish_brief
from .salary import MIN_COMPARISON_OBSERVATIONS, pay_benchmark


class Comparison(Contract):
    blockers: list[str]
    pay_blockers: list[str]
    disclosure_blockers: list[str]
    median_difference: float | None = None
    disclosure_difference: float | None = None


def _capture_date(brief: MarketBrief):
    cutoff = parse_date(brief.run_notes.as_of_utc)
    return cutoff.date() if cutoff else None


def _search_shape(brief: MarketBrief) -> set[tuple[str, int]]:
    return {
        (normalized(item["query"]["title"]), item["query"]["days"])
        for item in brief.run_notes.searches
    }


def compare_briefs(left: MarketBrief, right: MarketBrief, *, same_source: bool = True) -> Comparison:
    check_report(left, "compare")
    check_report(right, "compare")
    # A conflicting currency invalidates the band during publication. Keep the reason.
    band_a, band_b = left.recommendations.salary_band, right.recommendations.salary_band
    left, right = publish_brief(left), publish_brief(right)
    blockers: list[str] = []
    a, b = left.run_notes, right.run_notes
    if left.run_id == right.run_id and same_source:
        blockers.append("Select two distinct saved searches")
    if a.versions != b.versions or a.versions.unknown_before_resume:
        blockers.append("Different or incomplete analysis versions")
    if not same_source or a.fixture != b.fixture or normalized(a.provider) != normalized(b.provider):
        blockers.append("Different data sources")
    if any(normalized(getattr(left.scope, key) or "") != normalized(getattr(right.scope, key) or "")
           for key in ("role", "seniority", "work_mode")):
        blockers.append("Different role, seniority, or work-mode filters")
    shape_a, shape_b = _search_shape(left), _search_shape(right)
    if (not shape_a or not shape_b or {days for _, days in shape_a} != {days for _, days in shape_b}
            or left.scope.days != right.scope.days):
        blockers.append("Different or unavailable search windows")
    if (date := _capture_date(left)) is None or date != _capture_date(right):
        blockers.append("Different or unavailable capture dates")
    if "partial" in (left.status, right.status):
        blockers.append("Incomplete search or review coverage")
    if any(notes.search_stop_reason != "approved_scope_exhausted" for notes in (a, b)):
        blockers.append("Both searches must exhaust their approved scope before comparing differences")
    elif any(
        not notes.counts.get("approved_queries")
        or notes.counts.get("exhausted_queries") != notes.counts["approved_queries"]
        or notes.counts.get("retrieved_queries") != len(shape)
        or len(shape) != notes.counts["approved_queries"]
        for notes, shape in ((a, shape_a), (b, shape_b))
    ):
        blockers.append("The saved receipts cannot verify complete approved query coverage")
    if shape_a != shape_b:
        blockers.append("Different executed title variants or variant windows")

    pay_a, pay_b = pay_benchmark(left), pay_benchmark(right)
    pay_blockers: list[str] = []
    if band_a and band_b and band_a.currency != band_b.currency:
        pay_blockers.append("Different pay currencies")
    elif "insufficient" in (pay_a.status, pay_b.status):
        pay_blockers.append("Insufficient comparable pay observations")
    if "directional" in (pay_a.status, pay_b.status):
        pay_blockers.append(
            "Median differences require complete, medium- or high-confidence samples with at least "
            "15 comparable postings and 50% coverage in each brief"
        )

    by_id_a = {item.id: item for item in left.insights}
    by_id_b = {item.id: item for item in right.insights}
    median_a, median_b = by_id_a.get("pay_median"), by_id_b.get("pay_median")
    if median_a and median_b and (
        median_a.formula_version == "unknown" or median_a.formula_version != median_b.formula_version
    ):
        pay_blockers.append("Different pay calculation versions")

    disclosure_a, disclosure_b = by_id_a.get("pay_disclosure"), by_id_b.get("pay_disclosure")
    disclosure_blockers: list[str] = []
    if any(item is None or item.value is None or item.denominator < MIN_COMPARISON_OBSERVATIONS
           for item in (disclosure_a, disclosure_b)):
        disclosure_blockers.append("Disclosure differences require at least 15 eligible postings in each brief")
    elif any(
        item.denominator != notes.accepted_ads or item.unit != "ratio"
        or item.support_count != len(item.posting_ids) or len(set(item.posting_ids)) != item.support_count
        or "observed_postings" not in findings
        or len(set(findings["observed_postings"].posting_ids)) != item.denominator
        or not set(item.posting_ids).issubset(findings["observed_postings"].posting_ids)
        or not isclose(item.value, item.support_count / item.denominator)
        for item, notes, findings in ((disclosure_a, a, by_id_a), (disclosure_b, b, by_id_b))
    ):
        disclosure_blockers.append("Disclosure counts do not match the saved posting sample")
    if disclosure_a and disclosure_b and (
        disclosure_a.formula_version == "unknown" or disclosure_a.formula_version != disclosure_b.formula_version
    ):
        disclosure_blockers.append("Different disclosure calculation versions")

    median = disclosure = None
    if not blockers and not pay_blockers and median_a and median_b:
        assert median_a.value is not None and median_b.value is not None
        median = median_b.value - median_a.value
    if not blockers and not disclosure_blockers and disclosure_a and disclosure_b:
        assert disclosure_a.value is not None and disclosure_b.value is not None
        disclosure = disclosure_b.value - disclosure_a.value
    return Comparison(
        blockers=blockers, pay_blockers=pay_blockers, disclosure_blockers=disclosure_blockers,
        median_difference=median, disclosure_difference=disclosure,
    )
