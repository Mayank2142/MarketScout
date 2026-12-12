"""Verify and package a saved run without contacting its providers."""

from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from .contracts import MarketBrief
from .evidence import EvidenceStore, fingerprint
from .grounding import parse_date
from .metrics import analyse_market
from .render import (
    ReportUnavailable,
    escape_markdown,
    publish_brief,
    render_markdown,
    source_markdown,
)
from .report import brief_summary, search_coverage, search_receipts

Journey = Literal["clear", "ambiguous"]


def _audit(store: EvidenceStore, brief: MarketBrief) -> None:
    run_id = brief.run_id
    notes = brief.run_notes
    cutoff = parse_date(notes.as_of_utc)
    if cutoff is None:
        raise ReportUnavailable("sample_integrity_failed")
    rows = store.accepted(run_id)
    pages = store.pages(run_id)
    if (
        notes.accepted_ads != len(rows)
        or notes.retrieved_pages != len(pages)
        or notes.searches != search_receipts(pages)
        or notes.analysed_ads != store.reviewed_count(run_id)
        or notes.usage != store.usage(run_id)
    ):
        raise ReportUnavailable("sample_integrity_failed")
    window = max((page["query"]["days"] for page in pages), default=brief.scope.days or 30)
    incomplete = brief.status == "partial"
    measured = analyse_market(
        brief.scope, rows, at=cutoff, window_days=window, incomplete=incomplete,
        recommendation_version=brief.recommendations.version,
    )
    summary = brief_summary(brief.scope, len(rows), measured.recommendations.salary_band, incomplete)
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
        "## Clarification",
        "",
    ]
    if not notes.exchanges:
        lines.extend(["The agent proceeded directly to search.", ""])
    for number, exchange in enumerate(notes.exchanges, 1):
        lines.extend([f"### Round {number}", ""])
        for question, answer in zip(exchange.questions, exchange.answers, strict=True):
            lines.extend([
                f"- **Agent** {escape_markdown(question)}",
                f"  **User** {escape_markdown(answer)}",
            ])
        lines.append("")
    lines.extend([
        "## Resolved scope",
        "",
        f"- **Role** {escape_markdown(brief.scope.role)}",
        f"- **Location** {escape_markdown(brief.scope.location)}",
        "",
        f"The run saved a {brief.status} brief from {notes.accepted_ads} relevant postings.",
        "",
        "[Read the brief](brief.md) · [View JSON](brief.json)",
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
    expected_fixture: bool, directory: Path,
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
    exchanges = brief.run_notes.exchanges
    if bool(exchanges) != (journey == "ambiguous"):
        raise ReportUnavailable("sample_journey_mismatch")
    if any(not item.questions or len(item.questions) != len(item.answers) for item in exchanges):
        raise ReportUnavailable("sample_integrity_failed")

    _audit(store, brief)
    _publish(directory, {
        "brief.json": (publish_brief(brief, manifest=manifest).model_dump_json(indent=2) + "\n").encode("utf-8"),
        "brief.md": render_markdown(brief, manifest=manifest).encode("utf-8"),
        "conversation.md": _conversation(brief, request, journey).encode("utf-8"),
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
