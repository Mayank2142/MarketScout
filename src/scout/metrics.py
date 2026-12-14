"""Deterministic demand, compensation, skills and hiring-outlook calculations."""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from .adzuna import CURRENCIES
from .contracts import (
    Confidence,
    Extraction,
    Finding,
    HiringRequest,
    Outlook,
    PayBand,
    Posting,
    Recommendations,
)
from .grounding import contains, ground, normalized, parse_date, skill_choices
from .salary import (
    MIN_PAY_OBSERVATIONS,
    PayObservation,
    comparable_benchmark,
    observe_pay,
    salary_guidance,
)

_PAY_VERSION = "base-pay-v11"

_FORMULA_VERSION = "v1"
_UNKNOWN_EMPLOYERS = {"unknown", "confidential", "undisclosed", "not provided", "n/a", "na"}
_TITLE_LEVELS = re.compile(r"\b(?:senior|sr|junior|jr|staff|lead|principal|intern|graduate|entry[- ]level)\b")


@dataclass(frozen=True)
class MarketMetrics:
    findings: list[Finding]
    recommendations: Recommendations
    outlook: Outlook
    counts: dict[str, int]
    limitations: list[str]


def confidence(support: int, coverage: float, *, ceiling: Confidence = "High") -> Confidence:
    if support >= 50 and coverage >= 0.8 and ceiling == "High":
        return "High"
    if support >= 15 and coverage >= 0.5 and ceiling != "Low":
        return "Medium"
    return "Low"


def percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    if not 0 <= fraction <= 1:
        raise ValueError("Percentile fraction must be between 0 and 1.")
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = int(index)
    part = index - lower
    return ordered[lower] * (1 - part) + ordered[min(lower + 1, len(ordered) - 1)] * part


def _ratio(numerator: int, denominator: int) -> float:
    return numerator / denominator if denominator else 0.0


def employer_key(value: str | None) -> str | None:
    name = normalized(value or "").replace(",", "").strip(" .")
    return name if name and name not in _UNKNOWN_EMPLOYERS else None


def _within(day: datetime, at: datetime, days: int) -> bool:
    return at - timedelta(days=days) <= day <= at


def _finding(
    name: str, statement: str, ids: list[str], denominator: int, value: float | None,
    unit: str, window: str, coverage: float, ceiling: Confidence, caveat: str | None = None,
    *, formula_version: str = _FORMULA_VERSION,
) -> Finding:
    return Finding(
        id=name, statement=statement, confidence=confidence(len(ids), coverage, ceiling=ceiling),
        support_count=len(ids), denominator=denominator, posting_ids=sorted(ids),
        value=value, unit=unit, window=window, caveat=caveat, formula_version=formula_version,
    )


def _outlook(
    scope: HiringRequest, dated: dict[str, datetime], employers: dict[str, str],
    at: datetime, total: int, incomplete: bool,
) -> Outlook:
    cohort = {pid for pid, day in dated.items() if _within(day, at, 30)}
    missing_dates = total - len(dated)
    date_coverage = _ratio(len(cohort), len(cohort) + missing_dates)
    employer_counts = Counter(employers[pid] for pid in cohort if pid in employers)
    employer_ads = sum(employer_counts.values())
    employer_coverage = _ratio(employer_ads, len(cohort))
    leading = _ratio(max(employer_counts.values(), default=0), employer_ads)
    recent = _ratio(sum(_within(dated[pid], at, 7) for pid in cohort), len(cohort))
    inputs = {
        "initial_window_days": 30, "dated_ads_in_cohort": len(cohort),
        "date_coverage": date_coverage, "employer_coverage": employer_coverage,
        "known_employers": len(employer_counts), "leading_employer_share": leading,
        "last_7_day_share": recent, "incomplete_coverage": incomplete,
    }
    gaps = []
    if incomplete:
        gaps.append("retrieval or review was incomplete")
    if scope.days is not None and scope.days < 30:
        gaps.append(f"the requested window was only {scope.days} days")
    if len(cohort) < 30:
        gaps.append(f"the sample contained {len(cohort)} of the 30 required dated postings")
    if date_coverage < 0.8:
        gaps.append("date coverage was below 80%")
    if employer_coverage < 0.8:
        gaps.append("employer coverage was below 80%")
    if gaps:
        return Outlook(
            label="Competitive", assessed=False, confidence="Low",
            reason="Insufficient evidence to judge hiring difficulty because " + ", ".join(gaps) + ".",
            inputs=inputs,
        )
    if len(employer_counts) >= 15 and leading <= 0.35 and recent >= 0.35:
        label = "Hard to fill"
        reason = "Recent postings and broad employer participation indicate sustained demand pressure."
    elif 2 <= len(employer_counts) <= 8 and leading <= 0.5 and recent < 0.15:
        label = "Favourable"
        reason = "Few employers and limited recent postings indicate lower observed demand pressure."
    else:
        label = "Competitive"
        reason = "Employer participation and recent postings indicate mixed demand pressure."
    ceiling = "Medium" if leading > 0.5 else "High"
    return Outlook(
        label=label, assessed=True,
        confidence=confidence(len(cohort), min(date_coverage, employer_coverage), ceiling=ceiling),
        reason=(f"{len(employer_counts)} known employers and {round(recent * len(cohort))} of "
                f"{len(cohort)} dated ads in the last week. {reason}"),
        inputs=inputs,
    )


def _pay_currency(scope: HiringRequest, observations: dict[str, PayObservation]) -> str | None:
    if scope.currency:
        return scope.currency.strip().upper()
    available = Counter(
        item.currency for item in observations.values()
        if item.annual is not None and item.currency
    )
    local = CURRENCIES.get(scope.country)
    if local in available or not available:
        return local
    return min(available, key=lambda currency: (-available[currency], currency))


def _pay_findings(
    scope: HiringRequest,
    rows: list[tuple[Posting, Extraction]],
    window: str,
    ceiling: Confidence, *, incomplete: bool,
) -> tuple[list[Finding], PayBand | None, str, dict[str, int], list[str]]:
    observations = {
        posting.posting_id: observe_pay(posting, extraction, scope.country, location=scope.location)
        for posting, extraction in rows
    }
    total = len(rows)
    disclosed = [pid for pid, item in observations.items() if item.disclosed]
    currency = _pay_currency(scope, observations)
    comparable = {
        pid: item.annual for pid, item in observations.items()
        if item.annual is not None and item.currency == currency
    }
    values = list(comparable.values())
    quartiles = [percentile(values, p) for p in (0.25, 0.5, 0.75)]
    disclosure = _ratio(len(disclosed), total)
    pay_label = f"{currency} per year" if currency else "annual pay"
    # A sample size cannot turn assumed hours into observed hours.
    assumed = sum(observations[pid].assumed_hours for pid in comparable)
    out = [_finding(
        "pay_disclosure",
        f"{len(disclosed)} of {total} relevant postings disclosed verified pay ({disclosure:.0%})."
        if total else "Pay disclosure is unavailable because no relevant postings were observed.",
        disclosed, total, disclosure if total else None, "ratio", window, disclosure, ceiling,
        "Includes verified one-sided pay disclosures.",
        formula_version=_PAY_VERSION,
    )]
    for ident, title, amount in zip(
        ("pay_q1", "pay_median", "pay_q3"),
        ("First quartile", "Median", "Third quartile"),
        quartiles, strict=True,
    ):
        out.append(_finding(
            ident, f"{title} comparable pay was {currency} {amount:,.0f} per year."
            if amount is not None else f"{title} comparable pay is unavailable.",
            list(comparable), total, amount, pay_label, window,
            _ratio(len(comparable), total), "Low" if assumed else ceiling,
            "Fewer than five comparable postings support this estimate."
            if 0 < len(comparable) < MIN_PAY_OBSERVATIONS else
            f"Annualization assumed full-time hours for {assumed} postings." if assumed else None,
            formula_version=_PAY_VERSION,
        ))

    counts = {
        "disclosed_pay_ads": len(disclosed), "comparable_pay_ads": len(comparable),
        "other_pay_currency_ads": sum(
            item.annual is not None and item.currency != currency for item in observations.values()
        ),
        "assumed_full_time_hours_ads": assumed,
    }
    counts.update(Counter(f"pay_excluded_{item.reason}" for item in observations.values() if item.reason))
    low, _, high = quartiles
    outliers = 0
    if len(comparable) >= MIN_PAY_OBSERVATIONS and low is not None and high is not None:
        spread = high - low
        outliers = sum(value < low - 3 * spread or value > high + 3 * spread for value in values)
    counts["flagged_pay_outliers"] = outliers
    notes = ["Pay estimates use comparable annual base-pay observations in one currency."]
    if counts["other_pay_currency_ads"]:
        notes.append("Amounts in other currencies were excluded from the salary distribution.")
    uncertain = sum(n for key, n in counts.items() if key.startswith("pay_excluded_")
                    and key.endswith("_weekly_hours"))
    if bounded := counts.get("pay_excluded_one_sided"):
        notes.append(f"Excluded {bounded} one-sided pay disclosures. A floor or ceiling cannot establish a midpoint.")
    conflicts = sum(counts.get(f"pay_excluded_conflicting_pay_{kind}", 0) for kind in ("sources", "claims"))
    if conflicts:
        notes.append(f"Excluded {conflicts} postings with conflicting pay amounts or unresolved alternatives.")
    if uncertain:
        notes.append(f"Excluded {uncertain} hourly disclosures from annual comparison because weekly hours "
                     "were variable, conflicting or unverified.")
    if any((o.reason or "").endswith("_paid_weeks") for o in observations.values()):
        notes.append("Limited or uncertain paid weeks prevented annualization of some disclosed rates.")
    if counts.get("pay_excluded_unverified_paid_months"):
        notes.append("The number of paid months was unclear for some monthly rates.")
    if counts.get("pay_excluded_unverified_pay_market"):
        notes.append("Location-specific pay could not be verified for the requested market and was excluded.")
    if any(o.paid_months and o.paid_months < 12 for o in observations.values()):
        notes.append("Limited monthly schedules use the stated number of paid months per year.")
    if any(o.reason == "inclusive_package" for o in observations.values()):
        notes.append("Inclusive compensation packages were withheld because base pay could not be isolated.")
    if counts["assumed_full_time_hours_ads"]:
        notes.append("Full-time hourly pay was annualized using 2,080 hours where weekly hours were unspecified.")
    if outliers:
        notes.append("Flagged unusual pay values remain in the percentile calculation.")
    benchmark = comparable_benchmark(
        len(comparable), total, incomplete or bool(counts["assumed_full_time_hours_ads"])
    )
    guidance = salary_guidance(benchmark, counts)
    if low is not None and high is not None and len(comparable) >= MIN_PAY_OBSERVATIONS and currency:
        band = PayBand(low=low, high=high, currency=currency, observations=len(comparable))
        return out, band, guidance, counts, notes
    return out, None, guidance, counts, notes


def _representative_title(
    scope: HiringRequest, rows: list[tuple[Posting, Extraction]], window: str, ceiling: Confidence,
) -> tuple[str, Finding | None]:
    role = normalized(scope.role)
    allowed_levels = set(_TITLE_LEVELS.findall(normalized(f"{scope.role} {scope.seniority or ''}")))
    variants: dict[str, list[Posting]] = defaultdict(list)
    for posting, _ in rows:
        title = normalized(posting.title)
        if (len(title) <= 120 and contains(title, role)
                and set(_TITLE_LEVELS.findall(title)) <= allowed_levels):
            variants[title].append(posting)
    if not variants:
        return scope.role, None
    best = min(variants, key=lambda title: (-len(variants[title]), title != role, title))
    examples = variants[best]
    if len(examples) < 2 or len(examples) * 4 < len(rows):
        return scope.role, None
    names = Counter(" ".join(posting.title.split()) for posting in examples)
    title = min(names, key=lambda name: (-names[name], name != scope.role, name))
    count = len(examples)
    return title, _finding(
        "title_recommendation", f"{title} appeared as a job title in {count} of {len(rows)} relevant postings.",
        [posting.posting_id for posting in examples], len(rows), count, "postings", window, 1.0, ceiling,
        "Equivalent casing and whitespace were grouped.", formula_version="title-evidence-v1",
    )


def _requested_skills(
    rows: list[tuple[Posting, Extraction]], text_ads: int, window: str, ceiling: Confidence,
) -> tuple[list[str], list[Finding], list[str]]:
    by_skill: dict[str, dict[str, str]] = defaultdict(dict)
    for posting, review in rows:
        choices = skill_choices(posting)
        if not choices and not any(mention.requirement != "mentioned" for mention in review.skills):
            continue
        verified_skills = ground(review, posting).skills
        labels = {item.label for item in verified_skills}
        for group in sorted(choices):
            if labels.issuperset(group):
                for name in group:
                    by_skill[name][posting.posting_id] = " or ".join(group)
        # An independent request for this skill takes priority over an alternative.
        for verified in verified_skills:
            if verified.requirement != "mentioned":
                by_skill[verified.label][posting.posting_id] = verified.requirement
    required = {name: sum(kind == "required" for kind in ids.values()) for name, ids in by_skill.items()}
    ranked = sorted(by_skill, key=lambda name: (-len(by_skill[name]), -required[name], name.casefold(), name))[:5]
    findings = []
    choices_in_report: set[str] = set()
    for position, name in enumerate(ranked, 1):
        ids = list(by_skill[name])
        count = len(ids)
        kinds = Counter(by_skill[name].values())
        groups = sorted(set(kinds) - {"required", "preferred"})
        breakdown = f"{kinds['required']} required, {kinds['preferred']} preferred"
        if groups:
            choices_in_report.update(groups)
            breakdown += ", " + ", ".join(f"{kinds[group]} as a choice of {group}" for group in groups)
        findings.append(_finding(
            f"requested_skill_{position}",
            f"{name} was requested in {count} of {text_ads} available snippets "
            f"({breakdown}).",
            ids, text_ads, count, "postings", window, _ratio(text_ads, len(rows)), ceiling,
            "Counts include verified explicit requests once per posting.", formula_version="requested-skill-v10",
        ))
    return ranked, findings, sorted(choices_in_report)


def analyse_market(
    scope: HiringRequest,
    accepted: list[tuple[Posting, Extraction]],
    *,
    at: datetime,
    window_days: int,
    incomplete: bool,
    recommendation_version: Literal["v1", "v2"] = "v2",
) -> MarketMetrics:
    # Stable identities keep every calculation independent of batch and input order.
    rows_by_id = {posting.posting_id: (posting, result) for posting, result in accepted}
    ids = sorted(rows_by_id)
    rows = [rows_by_id[pid] for pid in ids]
    total = len(rows)
    window = f"Approved search window of up to {window_days} days"
    dated = {
        posting.posting_id: day
        for posting, _ in rows
        if (day := parse_date(posting.posted_at)) is not None and day <= at
    }
    employers = {
        posting.posting_id: name for posting, _ in rows if (name := employer_key(posting.employer))
    }
    employer_counts = Counter(employers.values())
    dominant = _ratio(max(employer_counts.values(), default=0), len(employers)) > 0.5
    ceiling = "Medium" if incomplete or dominant else "High"
    findings = [_finding(
        "observed_postings", f"The search observed {total} relevant unique postings.",
        ids, total, total, "postings", window, 1.0 if total else 0.0, ceiling,
        "This is an observed sample of postings.",
    )]
    for days in (7, 30):
        recent = [pid for pid, day in dated.items() if _within(day, at, days)]
        findings.append(_finding(
            f"recent_{days}d",
            f"{len(recent)} of {len(dated)} dated postings appeared in the last {days} days."
            if dated else f"Posting dates could not verify activity in the last {days} days.",
            recent, len(dated), len(recent) if dated else None, "postings",
            f"Last {days} days within the observed search sample",
            _ratio(len(dated), total), ceiling,
            "The denominator includes only postings with usable dates.",
        ))

    employer_display = {}
    for posting, _ in rows:
        if posting.posting_id in employers:
            employer_display.setdefault(employers[posting.posting_id], posting.employer)
    ranked_employers = sorted(employer_counts, key=lambda name: (-employer_counts[name], name))
    for position, name in enumerate(ranked_employers[:5], 1):
        matches = [pid for pid, employer in employers.items() if employer == name]
        findings.append(_finding(
            f"employer_{position}",
            f"{employer_display[name]} appeared in {len(matches)} of {len(employers)} postings with known employers.",
            matches, len(employers), len(matches), "postings", window,
            _ratio(len(employers), total), ceiling,
        ))

    salary, band, salary_note, pay_counts, limitations = _pay_findings(scope, rows, window, ceiling, incomplete=incomplete)
    findings.extend(salary)
    text_ads = 0
    skills: dict[str, set[str]] = {}
    for posting, review in rows:
        if not posting.description.strip():
            continue
        text_ads += 1
        for mention in review.skills:
            skills.setdefault(mention.label, set()).add(posting.posting_id)
    rank = sorted(skills, key=lambda label: (-len(skills[label]), label.casefold(), label))
    for position, label in enumerate(rank[:10], 1):
        matches = sorted(skills[label])
        findings.append(_finding(
            f"skill_{position}", f"{label} was mentioned in {len(matches)} of {text_ads} available snippets.",
            matches, text_ads, len(matches), "postings", window,
            _ratio(text_ads, total), "Medium", "Snippet coverage limits this finding.",
        ))
    if not rank:
        limitations.append("No verified skill mentions were available in the reviewed snippets.")
    else:
        limitations.append("Skill counts describe mentions in available snippets.")
    if len(dated) < total:
        limitations.append("Some relevant postings had missing or invalid dates.")
    if len(employers) < total:
        limitations.append("Some relevant postings did not identify the employer.")
    if dominant:
        limitations.append("One employer supplied more than half of postings with known employers.")
    outlook = _outlook(scope, dated, employers, at, total, incomplete)
    limitations.append("Hiring outlook uses posting activity as a demand-pressure proxy.")
    recommendations = Recommendations(title=scope.role, salary_band=band, salary_note=salary_note, skills=rank[:5])
    if recommendation_version == "v2":
        title, title_finding = _representative_title(scope, rows, window, ceiling)
        requested, requested_findings, choices = _requested_skills(rows, text_ads, window, "Medium")
        findings.extend(requested_findings)
        if title_finding:
            findings.append(title_finding)
        recommendations = Recommendations(
            title=title, salary_band=band, salary_note=salary_note, skills=requested, version="v2",
            title_finding_id=title_finding.id if title_finding else None,
            skill_finding_ids=[finding.id for finding in requested_findings],
            skills_note=(
                f"Some postings accept {choices[0]} as alternatives. Check the individual posting before screening."
                if len(choices) == 1 and set(requested) == set(choices[0].split(" or ")) else
                "Check each posting for mandatory skills. The choices listed in the postings are "
                + ", ".join(choices) + "."
                if choices else
                "Each listed skill appeared in just one posting. Confirm these preferences with the hiring manager "
                "before using them to screen applicants."
                if requested_findings and all(f.support_count == 1 for f in requested_findings) else None
            ),
        )
    return MarketMetrics(
        findings,
        recommendations,
        outlook,
        {
            "dated_ads": len(dated), "known_employer_ads": len(employers),
            "analysed_text_ads": text_ads, **pay_counts,
        },
        limitations,
    )
