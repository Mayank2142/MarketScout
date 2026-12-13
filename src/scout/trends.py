"""Longitudinal samples. Cross-city comparison remains a separate, same-day operation."""

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from statistics import median

from .adzuna import CURRENCIES
from .contracts import MarketBrief, SearchPlan, SearchQuery
from .evidence import fingerprint
from .grounding import normalized, parse_date
from .policy import ReportUnavailable
from .salary import MIN_COMPARISON_OBSERVATIONS, pay_benchmark
from .search import propose_search
from .signals import deviation


def _query(q: SearchQuery):
    return normalized(q.country), normalized(q.location), normalized(q.title), q.days


def strategy(report: MarketBrief, manifest: dict) -> SearchPlan:
    review = report.run_notes.search_plan
    if review:
        return review.approved
    return propose_search(report.scope, manifest["limits"]["target"])


def signature(report: MarketBrief, manifest: dict, plan: SearchPlan) -> str:
    scope, notes = report.scope, report.run_notes
    if plan.scope != scope:
        raise ReportUnavailable("invalid_search_plan")
    return fingerprint({
        "filters": {k: normalized(v) if isinstance(v, str) else v for k, v in scope.model_dump().items()},
        "currency": (scope.currency or CURRENCIES.get(scope.country, "")).upper(),
        "provider": notes.provider, "fixture": notes.fixture, "target": plan.target_ads,
        "rounds": [[_query(q) for q in group] for group in plan.rounds],
        "versions": notes.versions.model_dump(),
        "method": {k: manifest.get(k) for k in (
            "search_version", "analysis_version", "model", "model_config", "limits",
        )},
        # Optional findings (e.g. a requested skill) can disappear between samples.
        "pay_formula": next((f.formula_version for f in report.insights if f.id == "pay_median"), None),
        "recommendations": report.recommendations.version,
    })


@dataclass
class Capture:
    time: datetime
    run: str | None
    reason: str | None
    stop: str | None = None
    start: datetime | None = None
    ids: dict[str, str | None] | None = None
    size: int | None = None
    pay: int | None = None
    median: float | None = None
    skills: dict[str, int] | None = None
    snippets: int = 0


def capture(report: MarketBrief, plan: SearchPlan, rows) -> Capture:
    notes = report.run_notes
    end = parse_date(notes.as_of_utc)
    if not end:
        raise ReportUnavailable("invalid_saved_brief")
    allowed = {_query(q) for group in plan.rounds for q in group}
    actual = {_query(SearchQuery.model_validate(s["query"])) for s in notes.searches}
    window = max((q[3] for q in actual), default=None)
    versions = notes.versions
    postings = {}
    skills = Counter()
    for ad, extraction in rows:
        # Conservative repost hint. A similar vacancy with a new ID need not be the same job.
        postings[ad.source_id] = fingerprint([normalized(ad.title), normalized(ad.employer),
                                              sorted(normalized(x) for x in ad.locations)]) if ad.employer else None
        skills.update({s.label for s in extraction.skills if s.requirement == "required"})
    size = notes.accepted_ads
    reason = None
    if report.status != "complete" or notes.search_stop_reason != "approved_scope_exhausted":
        reason = "Incomplete search or review"
    elif versions.unknown_before_resume or "unknown" in (
        versions.catalog, versions.normalization, versions.formula, versions.data_policy,
    ) or any(f.formula_version == "unknown" for f in report.insights):
        reason = "Method version unavailable"
    elif (not allowed or allowed != actual or any(notes.counts.get(k) != len(allowed)
          for k in ("approved_queries", "retrieved_queries", "exhausted_queries"))
          or any(notes.counts.get(k) for k in ("unreviewed", "over_cap", "invalid_provider_rows"))):
        reason = "Search receipts do not confirm full coverage"
    elif len(rows) != size or len(postings) != size or "" in postings:
        reason = "Missing or duplicate evidence"
    elif size < MIN_COMPARISON_OBSERVATIONS:
        reason = "Fewer than 15 relevant postings"
    bench = pay_benchmark(report)
    median = None
    if not reason and bench.status == "supported":
        median = next(f.value for f in report.insights if f.id == "pay_median")
    snippets = sum(bool(ad.description.strip()) for ad, _ in rows)
    if snippets < MIN_COMPARISON_OBSERVATIONS or report.recommendations.version != "v2":
        skills.clear()
        snippets = 0
    return Capture(end, report.run_id, reason, notes.search_stop_reason,
                   end - timedelta(days=window) if window else None,
                   postings, size, bench.observations, median, dict(skills), snippets)


def weekly_checks(history):
    """Screen only consecutive weekly observations of the same watch."""
    weeks = []
    for point in history:
        if point["reason"] == "Already captured this UTC day":
            continue
        if point["reason"] or not point.get("size") or point.get("pay") is None:
            weeks.clear()
            continue
        day = datetime.fromisoformat(point["at"]).date()
        if weeks and (day - weeks[-1][0]).days != 7:
            weeks.clear()
        size, coverage, salary = point["size"], point["pay"] / point["size"], point["median"]
        baseline = weeks[-8:]
        if len(baseline) >= 5:
            counts = [w[1] for w in baseline]
            if deviation(size, counts, max(5, .25 * median(counts))):
                point.setdefault("checks", []).append("Unusual posting count. Check retrieval and reposts.")
            if deviation(coverage, [w[2] for w in baseline], .2):
                point.setdefault("checks", []).append("Unusual change in comparable pay coverage.")
            salaries = [w[3] for w in baseline]
            if salary and all(salaries) and deviation(salary, salaries, .25 * median(salaries)):
                point.setdefault("checks", []).append("Unusual median. Verify period, currency and base pay.")
        weeks.append((day, size, coverage, salary))
    return len(weeks)


def timeline(captures: list[Capture], threshold: int | None, now: datetime) -> dict:
    """Recompute from authorized evidence. Every chart point is a real observation."""
    history, alerts = [], []
    previous = None
    seen, patterns, dates = set(), set(), set()
    streak = []
    valid = 0

    def alert(rule, item, message):
        alerts.append({"rule": rule, "run": item.run, "message": message})

    for item in sorted(captures, key=lambda c: (c.time, c.run or "")):
        day = item.time.date()
        reason = item.reason
        if not reason and day in dates:
            reason = "Already captured this UTC day"
        point = {"at": item.time.isoformat(), "run": item.run, "reason": reason, "stop": item.stop,
                 "start": item.start.isoformat() if item.start else None, "size": item.size,
                 "pay": item.pay, "median": item.median if not reason else None,
                 "skills": item.skills if not reason else {}, "snippets": item.snippets, "overlap": False,
                 "shared": None, "new_ids": None, "possible_reposts": None}
        if history and (day - datetime.fromisoformat(history[-1]["at"]).date()).days > 7:
            history.append({"at": (datetime.fromisoformat(history[-1]["at"]) + timedelta(days=7)).isoformat(),
                            "run": None, "reason": "Missing weekly capture"})
            streak.clear()
        history.append(point)
        if reason:
            if day not in dates:
                streak.clear()
            continue
        dates.add(day)
        valid += 1
        if previous:
            new_ids = set(item.ids) - seen
            point.update(overlap=item.start < previous.time, shared=len(item.ids.keys() & previous.ids.keys()),
                         new_ids=len(new_ids),
                         possible_reposts=sum(item.ids[k] in patterns for k in new_ids))
        seen.update(item.ids)
        patterns.update(v for v in item.ids.values() if v)
        alert("capture", item, f"Qualifying capture with {item.size} relevant postings.")
        if threshold and streak:
            diff = 100 * (item.pay / item.size - previous.pay / previous.size)
            if item.median is not None and diff + 1e-9 >= threshold:
                alert("pay", item, f"Comparable pay coverage improved by {diff:.1f} percentage points.")
        streak = streak[-2:] + [item]
        if threshold and len(streak) == 3:
            repeated = sorted(skill for skill in item.skills
                              if all(c.snippets >= MIN_COMPARISON_OBSERVATIONS and
                                     c.skills.get(skill, 0) * 100 >= threshold * c.snippets for c in streak))
            if repeated:
                alert("skills", item, f"Required in at least {threshold}% of each of three samples: "
                      + ", ".join(repeated[:5]) + ".")
        previous = item
    if previous and now - previous.time >= timedelta(days=14):
        alert("stale", previous, "No qualifying capture in the last 14 days.")
    return {"points": history, "qualifying": valid, "alerts": alerts[::-1], "weekly": weekly_checks(history)}
