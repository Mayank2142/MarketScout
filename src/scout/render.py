"""Read-only report retrieval, safe Markdown and atomic local exports."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from .adzuna import safe_source_url
from .contracts import (
    AdzunaAttribution,
    ClaimReference,
    Finding,
    MarketBrief,
    PayBenchmark,
    PublishedBrief,
    RunNotes,
    ScopeRevision,
    SearchPlan,
)
from .evidence import EvidenceStore, fingerprint
from .grounding import ground
from .metrics import employer_key
from .policy import ADZUNA, ReportUnavailable, check_report
from .report import brief_summary, search_coverage
from .salary import (
    MIN_PAY_OBSERVATIONS,
    PAY_LABELS,
    compensation_mentions,
    observe_pay,
    pay_benchmark,
)

_MARKDOWN = re.compile(r"([\\\x60*_\[\]{}()#+!|~])")
_URL_PREFIX = re.compile(r"\b(?:[a-z][a-z0-9+.-]*://|www\.)", re.IGNORECASE)
_SECTIONS = (
    ("Demand and employers", ("observed_", "recent_", "employer_")),
    ("Compensation", ("pay_",)),
    ("Skills", ("skill_", "requested_skill_")),
)


def escape_markdown(value) -> str:
    # Keep untrusted strings inside a single text element and prevent autolinks.
    plain = " ".join(str(value).split())
    plain = _URL_PREFIX.sub(
        lambda match: (
            match.group(0).replace(":", "[:]")
            if ":" in match.group(0) else match.group(0)[:-1] + "[.]"
        ),
        plain,
    )
    plain = re.sub(r"(?<=\w)@(?=[\w.])", "[at]", plain)
    plain = plain.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return _MARKDOWN.sub(lambda char: "\\" + char.group(0), plain)


def read_report(
    store: EvidenceStore, run_id: str, action: str, *, source: str | None = None, revision: int | None = None,
) -> MarketBrief:
    brief = store.brief(run_id, revision=revision)
    if brief is None:
        raise ReportUnavailable("brief_not_available")
    check_report(brief, action, source=source, manifest=store.manifest(run_id))
    return brief


def _reference(brief: MarketBrief, finding: Finding, posting: dict | None = None) -> ClaimReference:
    # Only hash the visible projection. Never expose a brute-forceable digest of withheld pay.
    notes = brief.run_notes
    source = "fixture" if notes.fixture else "live"
    content = {
        "source": source, "provider": notes.provider, "run_id": brief.run_id,
        "scope": brief.scope.model_dump(), "captured": notes.as_of_utc,
        "finding": finding.model_dump(exclude={"reference"}), "posting": posting,
    }
    if notes.revision:
        content["revision"] = notes.revision.number
    return ClaimReference(
        source=source, run_id=brief.run_id, finding_id=finding.id,
        posting_id=posting["posting_id"] if posting else None,
        formula_version=finding.formula_version, content_digest=fingerprint(content),
    )


def source_markdown(notes: RunNotes) -> str:
    if attribution := notes.source_attribution:
        return f"[{attribution.label}]({attribution.url})"
    return escape_markdown(notes.provider)


def describe_search_plan(plan: SearchPlan) -> str:
    titles = ", ".join(map(escape_markdown, [plan.scope.role, *sorted(plan.alternate_titles)]))
    widest = max(query.days for queries in plan.rounds for query in queries)
    return (
        f"{plan.target_ads} relevant postings · {escape_markdown(plan.scope.location)} "
        f"({escape_markdown(plan.scope.country.upper())}) · {plan.initial_days} days initially, "
        f"up to {widest} days · {titles}"
    )


def describe_scope_revision(revision: ScopeRevision) -> str:
    old, new = revision.before, revision.after
    return (
        f"Scope changed from {escape_markdown(old.role)} in {escape_markdown(old.location)} "
        f"to {escape_markdown(new.role)} in {escape_markdown(new.location)}."
    )


def _salary_guidance(benchmark: PayBenchmark, counts: dict[str, int]) -> str:
    """Explain what the pay sample supports using only publishable aggregates."""
    n = benchmark.observations
    if benchmark.status == "insufficient":
        if n >= MIN_PAY_OBSERVATIONS:
            return "The pay evidence could not be reconciled. Verify the source postings before setting a range."
        missing = MIN_PAY_OBSERVATIONS - n
        noun = "posting" if missing == 1 else "postings"
        advice = f"Verify at least {missing} more comparable base-pay {noun} in one currency before setting a range."
        if counts.get("pay_excluded_inclusive_package"):
            return f"{advice} Ask for fixed pay separately from bonuses and benefits."
        if counts.get("pay_excluded_unverified_pay_market"):
            return f"{advice} Confirm which salary applies to the selected location."
        if any(value and key.endswith(("_paid_months", "_paid_weeks", "_weekly_hours"))
               for key, value in counts.items()):
            return f"{advice} Confirm paid hours and the length of the working year."
        return advice
    description = f"The range covers the middle half of {n} comparable annual base-pay observations."
    if benchmark.status == "directional":
        return f"{description} Use it for initial research and verify local rates before setting an offer."
    return description


def publish_brief(brief: MarketBrief, *, manifest: dict | None = None) -> PublishedBrief:
    """Build the public view while preserving raw audit findings in the store."""
    policy = check_report(brief, "read", manifest=manifest)
    if len({item.id for item in brief.insights}) != len(brief.insights):
        raise ReportUnavailable("invalid_saved_brief")
    benchmark = pay_benchmark(brief)
    band = brief.recommendations.salary_band if benchmark.status != "insufficient" else None
    findings = []
    for finding in brief.insights:
        if finding.id in PAY_LABELS:
            if benchmark.status == "insufficient":
                finding = finding.model_copy(update={
                    "value": None,
                    "statement": f"{PAY_LABELS[finding.id]} · Insufficient sample",
                    "caveat": f"Annual pay benchmarks require at least {MIN_PAY_OBSERVATIONS} comparable postings.",
                })
            elif benchmark.status == "directional" and not (finding.caveat or "").startswith("Directional estimate."):
                finding = finding.model_copy(update={
                    "caveat": "Directional estimate." + (f" {finding.caveat}" if finding.caveat else ""),
                })
        findings.append(finding.model_copy(update={"reference": _reference(brief, finding)}))
    fields = brief.model_dump(exclude={"pay_benchmark"})
    fields["summary"] = brief_summary(
        brief.scope, benchmark.eligible, band, brief.status == "partial",
        directional=benchmark.status == "directional", findings=brief.insights,
    )
    notes = brief.run_notes
    # A target and a per-query page cap can both be reached on the same run.
    cap = (manifest or {}).get("limits", {}).get("pages_per_variant")
    if brief.status == "partial" and isinstance(cap, int) and cap > 0:
        for page in notes.searches:
            total = page.get("provider_total")
            if page["page"] != cap or not isinstance(total, int):
                continue
            queried = page["query"]
            returned = sum(item["returned_rows"] for item in notes.searches if item["query"] == queried)
            if total > returned:
                reason = (f"The {cap}-page limit was reached for {queried['title']} over {queried['days']} days "
                          f"after {returned} results. The provider estimated {total} results for that query.")
                if reason not in notes.limitations:
                    notes = notes.model_copy(update={"limitations": [*notes.limitations, reason]})
    coverage = notes.search_coverage or search_coverage(brief.scope, notes, manifest or {})
    outlook = brief.hiring_outlook
    qualifier = "" if outlook.assessed else "Provisional · "
    recommendations = brief.recommendations.model_copy(update={
        "salary_band": band,
        "salary_note": _salary_guidance(benchmark, notes.counts),
    })
    if recommendations.version == "v1":
        # Historical recommendations used all mentions. Their original findings retain that evidence.
        recommendations = recommendations.model_copy(update={"skills": []})
    if not recommendations.skills:
        recommendations = recommendations.model_copy(update={
            "skills_note": "No explicit skill requests were verified in the available snippets. Check full descriptions before screening for mentioned skills."
            if recommendations.version == "v2" else "This historical brief recorded mentions only.",
        })
    return PublishedBrief(**{
        **fields, "insights": findings, "pay_benchmark": benchmark,
        "recommendations": recommendations,
        "run_notes": notes.model_copy(update={
            "search_coverage": coverage,
            "source_attribution": AdzunaAttribution() if policy is ADZUNA else None,
        }),
        "hiring_outlook": outlook.model_copy(update={"qualification": f"{qualifier}{outlook.confidence} confidence"}),
    })


def render_markdown(saved: MarketBrief, *, manifest: dict | None = None) -> str:
    check_report(saved, "export", manifest=manifest)
    brief = publish_brief(saved, manifest=manifest)
    notes = brief.run_notes
    lines = ["# Talent market brief", ""]
    if notes.archive_notice:
        source = "fixture" if notes.fixture else "live"
        lines.extend([f"> {escape_markdown(notes.archive_notice)}",
                      f"[Open latest brief in this workspace](/runs/{source}/{quote(brief.run_id, safe='')})", ""])
    if stamp := notes.revision:
        lines.extend([(f"**Verified revision {stamp.number}** · Parent {stamp.parent} · "
                      f"{escape_markdown(stamp.verified_utc)} · Rules `{stamp.rules_version}`"), ""])
    if notes.fixture:
        lines.extend(["> Synthetic fixture data.", ""])
    lines.extend([
        f"- **Role** {escape_markdown(brief.scope.role)}",
        f"- **Market** {escape_markdown(brief.scope.location)}",
        f"- **Status** {escape_markdown(brief.status.title())}",
        f"- **Search cutoff** {escape_markdown(notes.as_of_utc)}",
        f"- **Run ID** {escape_markdown(brief.run_id)}",
        "",
        escape_markdown(brief.summary),
    ])
    for title, prefixes in _SECTIONS:
        lines.extend(["", f"## {title}", ""])
        if title == "Compensation":
            pay = brief.pay_benchmark
            lines.extend([f"Comparable pay covered {pay.observations} of {pay.eligible} relevant postings.", ""])
        findings = [finding for finding in brief.insights if finding.id.startswith(prefixes)]
        for finding in findings:
            lines.append(
                f"- {escape_markdown(finding.statement)} "
                f"({finding.confidence} confidence · {finding.support_count} supporting "
                f"of {finding.denominator} eligible "
                f"· {escape_markdown(finding.id)})"
            )
            if finding.caveat:
                lines.append(f"  {escape_markdown(finding.caveat)}")
        if not findings:
            lines.append("The reviewed snippets provided no verified skill mentions.")

    recommendations = brief.recommendations
    lines.extend([
        "", "## Recommendations", "",
        f"- **Job title** {escape_markdown(recommendations.title)}",
    ])
    title_evidence = next((item for item in brief.insights if item.id == recommendations.title_finding_id), None)
    if title_evidence is not None:
        lines.append(f"  {escape_markdown(title_evidence.statement)} ({escape_markdown(title_evidence.id)})")
    else:
        lines.append("  Uses the approved hiring role.")
    if band := recommendations.salary_band:
        label = "Directional salary band" if brief.pay_benchmark.status == "directional" else "Salary band"
        lines.append(
            f"- **{label}** {escape_markdown(band.currency)} {band.low:,.0f} to "
            f"{band.high:,.0f} per year ({band.observations} comparable postings)"
        )
    else:
        lines.append("- **Salary band** Insufficient sample.")
    lines.append(f"- {escape_markdown(recommendations.salary_note)}")
    if recommendations.skills:
        lines.append("- **Requested skills to lead with** " + ", ".join(map(escape_markdown, recommendations.skills)))
    if recommendations.skills_note:
        prefix = "  " if recommendations.skills else "- **Requested skills to lead with** "
        lines.append(prefix + escape_markdown(recommendations.skills_note))

    outlook = brief.hiring_outlook
    lines.extend([
        "", "## Hiring outlook", "",
        f"**{escape_markdown(outlook.label)}** ({escape_markdown(outlook.qualification)})",
        "", escape_markdown(outlook.reason),
    ])
    lines.extend([
        "", "## Run notes", "",
        f"- **Source** {source_markdown(notes)}",
        f"- **Data policy** {escape_markdown(notes.versions.data_policy)}",
        f"- **Formula set** {escape_markdown(notes.versions.formula)}",
        f"- Reviewed {notes.analysed_ads} postings and accepted {notes.accepted_ads}.",
        f"- Retrieved {notes.retrieved_pages} pages.",
    ])
    if notes.versions.execution_mode:
        lines.extend([
            f"- **Execution** {notes.versions.execution_mode} · {escape_markdown(notes.versions.model or 'offline')}",
            f"- Provider attempts — {notes.usage.get('jobs_calls', 0)} jobs, {notes.usage.get('model_calls', 0)} model",
            (f"- Successful model selections {notes.counts.get('model_selections', 0)} · "
             f"successful review responses {notes.counts.get('model_review_calls_ok', 0)}"),
        ])
    if "approved_queries" in notes.counts:
        lines.append(
            f"- **Approved queries** {notes.counts['retrieved_queries']} of {notes.counts['approved_queries']} "
            f"retrieved, {notes.counts['exhausted_queries']} exhausted."
        )
    if coverage := notes.search_coverage:
        if coverage.target_ads is not None:
            lines.append(f"- **Relevant-posting target** {coverage.target_ads}")
        if coverage.expansion_rounds is not None:
            lines.append(f"- **Expansion rounds attempted** {coverage.expansion_rounds}")
        lines.append(f"- **Initial search window** {coverage.initial_window_days} days")
        if coverage.widest_retrieved_window_days is not None:
            lines.append(f"- **Widest retrieved window** {coverage.widest_retrieved_window_days} days")
        if coverage.shortfall:
            lines.append(f"- {escape_markdown(coverage.shortfall)}")
        elif coverage.stop_label:
            lines.append(f"- **Search stop** {escape_markdown(coverage.stop_label)}")
    if review := notes.search_plan:
        for label, plan in (("Proposed search plan", review.proposed), ("Approved search plan", review.approved)):
            lines.append(f"- **{label}** {describe_search_plan(plan)}")
    lines.extend(f"- {describe_scope_revision(revision)}" for revision in notes.scope_revisions)
    if notes.filter_sources:
        lines.append("- **Filter sources** " + ", ".join(
            f"{escape_markdown(name)} ({escape_markdown(origin)})"
            for name, origin in sorted(notes.filter_sources.items())
        ))
    for name, reason in sorted(notes.filter_adjustments.items()):
        lines.append(f"- **{escape_markdown(name.replace('_', ' ').title())} check** {escape_markdown(reason)}")
    for name, span in sorted(notes.filter_evidence.items()):
        lines.append(f"- **{escape_markdown(name.replace('_', ' ').title())} wording** “{escape_markdown(span)}”")
    if notes.currency_source and brief.scope.currency:
        source = "saved preference" if notes.currency_source == "preference" else "request"
        lines.append(f"- **Report currency** {escape_markdown(brief.scope.currency)} ({source})")
    windows = sorted({entry["query"]["days"] for entry in notes.searches})
    if windows:
        lines.append("- **Search windows** " + ", ".join(f"{days} days" for days in windows))
    lines.extend(f"- {escape_markdown(note)}" for note in notes.limitations)
    for exchange in notes.exchanges:
        for question, answer in zip(exchange.questions, exchange.answers, strict=True):
            lines.extend([f"- **Question** {escape_markdown(question)}", f"  **Answer** {escape_markdown(answer)}"])
    return "\n".join(lines) + "\n"


def render_export(store: EvidenceStore, run_id: str, format_name: str, *,
                  source: str | None = None, revision: int | None = None) -> str:
    brief = read_report(store, run_id, "export", source=source, revision=revision)
    if revision is not None:
        latest = read_report(store, run_id, "export", source=source).run_notes.revision
        if latest and revision < latest.number:
            brief.run_notes.archive_notice = (
                f"Historical revision {revision}. Use revision {latest.number} for current pay and skills. "
                f"Reopen run {run_id} or export it without --revision."
            )
    manifest = store.manifest(run_id)
    if format_name == "json":
        return publish_brief(brief, manifest=manifest).model_dump_json(indent=2) + "\n"
    if format_name == "md":
        return render_markdown(brief, manifest=manifest)
    raise ReportUnavailable("invalid_export_format")


def finding_evidence(store: EvidenceStore, run_id: str, finding_id: str, *, source: str | None = None) -> dict:
    brief = publish_brief(read_report(store, run_id, "evidence", source=source), manifest=store.manifest(run_id))
    finding = next((item for item in brief.insights if item.id == finding_id), None)
    if finding is None:
        raise ReportUnavailable("finding_not_found")
    allowed = set(finding.posting_ids)
    notes = brief.run_notes
    can_quote = check_report(brief, "evidence", source=source, manifest=store.manifest(run_id)).permits("quote")
    median = next((item for item in brief.insights if item.id == "pay_median"), None)
    cohort = set(median.posting_ids) if median else set()
    currency = brief.scope.currency
    if median and median.unit.endswith(" per year"):
        currency = median.unit.removesuffix(" per year")
    postings = []
    number = notes.revision.number if notes.revision else 0
    for posting, review in store.accepted(run_id, revision=number):
        if posting.posting_id not in allowed:
            continue
        row = {
            "posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
            "posted_at": posting.posted_at, "url": safe_source_url(posting.url),
        }
        row["employer_key"] = employer_key(posting.employer)
        verified = ground(review, posting)
        pay = observe_pay(posting, verified, brief.scope.country, location=brief.scope.location)
        comparable = posting.posting_id in cohort
        reason = pay.reason
        if not comparable and not reason:
            reason = "different_currency" if currency and currency != pay.currency else "outside_saved_cohort"
        row["pay"] = {
            "disclosed": pay.disclosed, "currency": pay.currency, "annual_midpoint": pay.annual,
            "weekly_hours": pay.weekly_hours, "paid_weeks": pay.paid_weeks, "paid_months": pay.paid_months,
            "source": pay.source, "assumed_full_time_hours": 2080 if pay.assumed_hours else None,
            "exclusion_reason": None if comparable else reason, "period": pay.period,
            "comparable": comparable, "components": compensation_mentions(posting.description),
            "quote": verified.pay_quote if can_quote and pay.source == "text" else None,
        }
        row["verified_skills"] = [
            {"label": item.label, "requirement": item.requirement, "quote": item.quote if can_quote else None}
            for item in verified.skills
        ]
        row["reference"] = _reference(brief, finding, row).model_dump(mode="json")
        postings.append(row)
    if (len(allowed) != len(finding.posting_ids) or len(postings) != len(allowed)
            or {row["posting_id"] for row in postings} != allowed):
        raise ReportUnavailable("invalid_saved_brief")
    return {
        "run_id": run_id, "finding": finding.model_dump(mode="json"), "postings": postings,
        "currency": currency, "captured": notes.as_of_utc, "relevant": notes.accepted_ads,
        "duplicate_rows": (
            notes.counts["duplicate_url_ads"] + notes.counts["duplicate_source_rows"]
            if {"duplicate_url_ads", "duplicate_source_rows"} <= notes.counts.keys() else None
        ),
    }


def write_export(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary: Path | None = None
    try:
        with NamedTemporaryFile(
            mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False,
            prefix=".scout-export-",
        ) as handle:
            temporary = Path(handle.name)
            handle.write(content)
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
