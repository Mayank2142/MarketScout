"""Verify and package a saved run without contacting its providers."""

import json
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from .adzuna import safe_source_url
from .analysis import ground_review
from .contracts import Extraction, MarketBrief, Posting, ReportRevision, SearchPlan
from .evidence import EvidenceStore, fingerprint, utc_now
from .grounding import parse_date
from .metrics import analyse_market
from .policy import check_report
from .render import (
    ReportUnavailable,
    describe_scope_revision,
    describe_search_plan,
    escape_markdown,
    publish_brief,
    render_markdown,
    source_markdown,
)
from .report import brief_summary, search_coverage, search_receipts
from .search import NORMALIZATION_VERSION, propose_search, query_counts

Journey = Literal["clear", "ambiguous"]


def _evidence_index(brief: MarketBrief, rows: list[tuple[Posting, Extraction]], pages: list[dict]) -> dict:
    first_seen = {}
    for page in pages:
        for posting_id in page["posting_ids"]:
            first_seen.setdefault(posting_id, page["retrieved_utc"])
    notes = brief.run_notes
    attribution = notes.source_attribution
    postings = {}
    for posting, _ in rows:
        if posting.posting_id not in first_seen:
            raise ReportUnavailable("sample_integrity_failed")
        postings[posting.posting_id] = {
            "observed_at_utc": first_seen[posting.posting_id],
            "url": safe_source_url(posting.url) if attribution and not notes.fixture else None,
        }
    findings = {}
    for finding in brief.insights:
        posting_ids = set(finding.posting_ids)
        if (
            finding.id in findings
            or finding.support_count != len(posting_ids)
            or len(finding.posting_ids) != len(posting_ids)
            or not posting_ids.issubset(postings)
        ):
            raise ReportUnavailable("sample_integrity_failed")
        findings[finding.id] = {
            "support_count": finding.support_count, "denominator": finding.denominator,
            "formula_version": finding.formula_version, "posting_ids": finding.posting_ids,
        }
    return {
        "schema_version": "1", "run_id": brief.run_id, "provider": notes.provider,
        "as_of_utc": notes.as_of_utc, "fixture": notes.fixture,
        "source_attribution": attribution.model_dump(mode="json") if attribution else None,
        "revision": notes.revision.model_dump(mode="json") if notes.revision else None,
        "findings": findings, "postings": postings,
    }


def _verify_model_evidence(store: EvidenceStore, brief: MarketBrief, pages: list[dict], rows: list) -> None:
    """Require model receipts for every executed query and accepted posting in a model-reviewed bundle."""
    def receipts(operation: str) -> list[dict]:
        return [json.loads(attempt["receipt_json"]) for attempt in store.calls(brief.run_id, operation)
                if attempt["outcome"] == "ok"]

    selections, reviews = receipts("model:search"), receipts("model:review")
    chosen = [q for result in selections for q in result["queries"]]
    reviewed = {r["posting_id"] for result in reviews for r in result["records"] if r["relevant"]}
    if (not pages or not selections or not reviews
            or len(selections) != brief.run_notes.counts.get("model_selections")
            or len(reviews) != brief.run_notes.counts.get("model_review_calls_ok")
            or any(page["query"] not in chosen for page in pages)
            or any(posting.posting_id not in reviewed for posting, _ in rows)):
        raise ReportUnavailable("sample_model_evidence_missing")


def reverify(store: EvidenceStore, run_id: str, *, source: str) -> MarketBrief:
    """Append an audited projection of the same accepted cohort. Never re-run retrieval."""
    brief = store.brief(run_id)
    if brief is None:
        raise ReportUnavailable("brief_not_available")
    manifest = store.manifest(run_id)
    for action in ("export", "evidence"):
        check_report(brief, action, source=source, manifest=manifest)
    notes = brief.run_notes
    previous = notes.revision
    if (previous.rules_version if previous else notes.versions.normalization) == NORMALIZATION_VERSION:
        _audit(store, brief)
        return brief
    parent = previous.number if previous else 0
    rows = [(p, ground_review(r, p, brief.scope.country))
            for p, r in store.accepted(run_id, revision=0)]
    _audit(store, brief, revised_rows=rows)
    notes.revision = ReportRevision(run_id=run_id, number=parent + 1, parent=parent,
                                    rules_version=NORMALIZATION_VERSION, verified_utc=utc_now())
    store.append_revision(brief, rows)
    return brief


def _audit(store: EvidenceStore, brief: MarketBrief, *,
           revised_rows: list[tuple[Posting, Extraction]] | None = None) -> dict:
    run_id = brief.run_id
    notes = brief.run_notes
    cutoff = parse_date(notes.as_of_utc)
    if cutoff is None:
        raise ReportUnavailable("sample_integrity_failed")
    number = notes.revision.number if notes.revision else 0
    rows = revised_rows if revised_rows is not None else store.accepted(run_id, revision=number)
    pages = store.pages(run_id)
    if (
        notes.accepted_ads != len(rows)
        or notes.retrieved_pages != len(pages)
        or notes.searches != search_receipts(pages)
        or notes.analysed_ads != store.reviewed_count(run_id)
        or notes.usage != store.usage(run_id)
    ):
        raise ReportUnavailable("sample_integrity_failed")
    if notes.versions.execution_mode in {"gemini", "openai"}:
        _verify_model_evidence(store, brief, pages, rows)
    window = max((page["query"]["days"] for page in pages), default=brief.scope.days or 30)
    incomplete = brief.status == "partial"
    measured = analyse_market(
        brief.scope, rows, at=cutoff, window_days=window, incomplete=incomplete,
        recommendation_version=brief.recommendations.version,
    )
    if revised_rows is not None:
        def unchanged(findings):
            return [f for f in findings if not f.id.startswith(("requested_skill_", "skill_", "pay_"))]

        if (unchanged(brief.insights) != unchanged(measured.findings)
                or measured.recommendations.title != brief.recommendations.title):
            raise ReportUnavailable("sample_integrity_failed")
        # Legacy reports used a shorter explanation. Never accept a changed label or cohort.
        inputs = measured.outlook.inputs
        previous_reason = (
            f"Insufficient evidence from {inputs['dated_ads_in_cohort']} dated ads and "
            f"{inputs['known_employers']} known employers in the 30-day cohort to judge hiring difficulty."
        )
        if ((notes.versions.execution_mode is None or brief.hiring_outlook.reason == previous_reason)
                and brief.hiring_outlook.model_dump(exclude={"reason"})
                == measured.outlook.model_dump(exclude={"reason"})):
            brief.hiring_outlook = measured.outlook
        brief.insights = measured.findings
        brief.recommendations = measured.recommendations
        notes.counts = {k: v for k, v in notes.counts.items() if not k.startswith("pay_excluded_")}
        notes.counts.update(measured.counts)
        replaced = (
            "Full-time hourly pay", "Amounts in other currencies", "Flagged unusual pay",
            "Skill counts describe", "No verified skill mentions", "Requested skills rechecked",
            "Limited or uncertain paid weeks", "The number of paid months", "Limited monthly schedules",
            "Location-specific pay", "Inclusive compensation packages",
        )
        retained = [s for s in notes.limitations if not s.startswith(replaced)
                    and not any(part in s for part in (
                        "hourly disclosures from annual comparison", "one-sided pay disclosures",
                        "postings with conflicting pay amounts",
                    ))]
        notes.limitations = list(dict.fromkeys([*measured.limitations, *retained]))
    summary = brief_summary(brief.scope, len(rows), measured.recommendations.salary_band, incomplete,
                            findings=measured.findings if notes.versions.execution_mode else None)
    if revised_rows is not None:
        brief.summary = summary
    if (
        measured.findings != brief.insights
        or measured.recommendations != brief.recommendations
        or measured.outlook != brief.hiring_outlook
        or summary != brief.summary
        or any(notes.counts.get(key) != count for key, count in measured.counts.items())
    ):
        raise ReportUnavailable("sample_integrity_failed")
    if notes.search_coverage is not None:
        expected = search_coverage(brief.scope, notes, store.manifest(run_id))
        actual = notes.search_coverage
        if (expected.model_dump(exclude={"expansion_rounds"}) != actual.model_dump(exclude={"expansion_rounds"})
                or (expected.expansion_rounds is not None and expected.expansion_rounds != actual.expansion_rounds)):
            raise ReportUnavailable("sample_integrity_failed")
    if notes.search_plan is not None and notes.search_plan.approved.scope != brief.scope:
        raise ReportUnavailable("sample_integrity_failed")
    if store.manifest(run_id).get("formula_version") == "v2":
        # Catalog aliases can change after publication. Audit against the actual frozen queries.
        manifest = store.manifest(run_id)
        if frozen := manifest.get("approved_plan"):
            approved = SearchPlan.model_validate(frozen)
            if (approved.scope != brief.scope or notes.search_plan and notes.search_plan.approved != approved
                    or any(page["query"] not in [q.model_dump() for group in approved.rounds for q in group]
                           for page in pages)):
                raise ReportUnavailable("sample_integrity_failed")
        else:
            approved = (notes.search_plan.approved if notes.search_plan else
                        propose_search(brief.scope, manifest["limits"]["target"]))
        counts = query_counts(approved, pages)
        if any(notes.counts.get(key) != value for key, value in counts.items()):
            raise ReportUnavailable("sample_integrity_failed")
        if (notes.search_stop_reason == "approved_scope_exhausted"
                and counts["approved_queries"] != counts["exhausted_queries"]):
            raise ReportUnavailable("sample_integrity_failed")
    if any(revision.after_clarifications > len(notes.exchanges) for revision in notes.scope_revisions):
        raise ReportUnavailable("sample_integrity_failed")
    return _evidence_index(brief, rows, pages)


def _conversation(brief: MarketBrief, request: str, journey: Journey) -> str:
    notes = brief.run_notes
    lines = [
        "# Hiring request and clarification",
        "",
        f"- **Run ID** {escape_markdown(brief.run_id)}",
        f"- **Journey** {journey.title()}",
        f"- **Data source** {'Synthetic fixture' if notes.fixture else source_markdown(notes)}",
        f"- **Search cutoff (UTC)** {escape_markdown(notes.as_of_utc)}",
        "",
        "## Initial request",
        "",
        escape_markdown(request),
        "",
        "## Run journey" if notes.search_plan else "## Clarification",
        "",
    ]
    if not notes.exchanges:
        lines.extend([
            "The agent paused for search-plan approval." if notes.search_plan
            else "The agent proceeded directly to search.", "",
        ])
    revisions = defaultdict(list)
    for revision in notes.scope_revisions:
        revisions[revision.after_clarifications].append(describe_scope_revision(revision))
    for revision_text in revisions[0]:
        lines.extend([revision_text, ""])
    for number, exchange in enumerate(notes.exchanges, 1):
        heading = "Clarification round" if notes.search_plan else "Round"
        lines.extend([f"### {heading} {number}", ""])
        for question, answer in zip(exchange.questions, exchange.answers, strict=True):
            lines.extend([
                f"- **Agent** {escape_markdown(question)}",
                f"  **User** {escape_markdown(answer)}",
            ])
        lines.append("")
        for revision_text in revisions[number]:
            lines.extend([revision_text, ""])
    if review := notes.search_plan:
        lines.extend(["## Search-plan approval", "", f"Approved {describe_search_plan(review.approved)}.", ""])
    lines.extend([
        "## Resolved scope",
        "",
        f"- **Role** {escape_markdown(brief.scope.role)}",
        f"- **Location** {escape_markdown(brief.scope.location)}",
        "",
        f"The run saved a {brief.status} brief from {notes.accepted_ads} relevant postings.",
        "",
        "[Read the brief](brief.md) · [View JSON](brief.json) · [Evidence index](evidence-index.json)",
    ])
    return "\n".join(lines) + "\n"


def _publish(directory: Path, files: dict[str, bytes]) -> None:
    if directory.exists():
        if directory.is_dir() and all(
            (target := directory / name).is_file() and target.read_bytes() == content
            for name, content in files.items()
        ):
            return
        raise ReportUnavailable("sample_output_exists")

    directory.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".scout-sample-", dir=directory.parent) as temporary:
        staging = Path(temporary) / "bundle"
        staging.mkdir()
        for name, content in files.items():
            (staging / name).write_bytes(content)
        try:
            staging.rename(directory)
        except OSError:
            if directory.exists():
                raise ReportUnavailable("sample_output_exists") from None
            raise


def write_sample(
    store: EvidenceStore, run_id: str, *, request: str, journey: Journey,
    expected_fixture: bool, directory: Path, recheck_skills: bool = False,
) -> dict:
    brief = store.brief(run_id)
    if brief is None:
        raise ReportUnavailable("brief_not_available")
    if brief.run_notes.fixture != expected_fixture:
        raise ReportUnavailable("sample_source_mismatch")
    manifest = store.manifest(run_id)
    if manifest.get("request_fingerprint") != fingerprint(request.strip()):
        raise ReportUnavailable("sample_request_mismatch")
    if brief.run_notes.provider != manifest.get("provider"):
        raise ReportUnavailable("sample_integrity_failed")
    check_report(brief, "export", manifest=manifest)
    check_report(brief, "evidence", manifest=manifest)
    exchanges = brief.run_notes.exchanges
    if bool(exchanges) != (journey == "ambiguous"):
        raise ReportUnavailable("sample_journey_mismatch")
    if any(not item.questions or len(item.questions) != len(item.answers) for item in exchanges):
        raise ReportUnavailable("sample_integrity_failed")

    if recheck_skills:
        if directory.exists():
            raise ReportUnavailable("sample_output_exists")
        brief = reverify(store, run_id, source="fixture" if expected_fixture else "live")
    evidence = _audit(store, brief)
    _publish(directory, {
        "brief.json": (publish_brief(brief, manifest=manifest).model_dump_json(indent=2) + "\n").encode("utf-8"),
        "brief.md": render_markdown(brief, manifest=manifest).encode("utf-8"),
        "conversation.md": _conversation(brief, request, journey).encode("utf-8"),
        "evidence-index.json": (json.dumps(evidence, indent=2) + "\n").encode("utf-8"),
    })
    return {
        "run_id": brief.run_id,
        "fixture": brief.run_notes.fixture,
        "journey": journey,
        "status": brief.status,
        "findings_verified": len(brief.insights),
        "accepted_ads": brief.run_notes.accepted_ads,
        "retrieved_pages": brief.run_notes.retrieved_pages,
        "output": str(directory),
    }
