"""Read-only report retrieval, safe Markdown and atomic local exports."""

import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from .adzuna import safe_source_url
from .contracts import MarketBrief, RunNotes
from .evidence import EvidenceStore
from .salary import observe_pay

_MARKDOWN = re.compile(r"([\\\x60*_\[\]{}()#+!|~])")
_URL_PREFIX = re.compile(r"\b(?:[a-z][a-z0-9+.-]*://|www\.)", re.IGNORECASE)
_SECTIONS = (
    ("Demand and employers", ("observed_", "recent_", "employer_")),
    ("Compensation", ("pay_",)),
    ("Skills", ("skill_",)),
)


class ReportUnavailable(ValueError):
    """A safe export or evidence error."""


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


def _report(store: EvidenceStore, run_id: str) -> MarketBrief:
    brief = store.brief(run_id)
    if brief is None:
        raise ReportUnavailable("brief_not_available")
    return brief


def source_markdown(notes: RunNotes) -> str:
    if attribution := notes.source_attribution:
        return f"[{attribution.label}]({attribution.url})"
    return escape_markdown(notes.provider)


def render_markdown(brief: MarketBrief) -> str:
    notes = brief.run_notes
    lines = ["# Talent market brief", ""]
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
    if band := recommendations.salary_band:
        lines.append(
            f"- **Salary band** {escape_markdown(band.currency)} {band.low:,.0f} to "
            f"{band.high:,.0f} per year ({band.observations} comparable postings)"
        )
    lines.append(f"- {escape_markdown(recommendations.salary_note)}")
    if recommendations.skills:
        lines.append("- **Skills to consider** " + ", ".join(map(escape_markdown, recommendations.skills)))

    outlook = brief.hiring_outlook
    lines.extend(["", "## Hiring outlook", "", escape_markdown(outlook.reason)])
    label = "Assessment label" if outlook.assessed else "Compatibility label"
    lines.append(f"**{label}** {escape_markdown(outlook.label)} ({outlook.confidence} confidence)")
    lines.extend([
        "", "## Run notes", "",
        f"- **Source** {source_markdown(notes)}",
        f"- Reviewed {notes.analysed_ads} postings and accepted {notes.accepted_ads}.",
        f"- Retrieved {notes.retrieved_pages} pages.",
    ])
    if notes.search_stop_reason:
        lines.append(f"- **Search stop** {escape_markdown(notes.search_stop_reason.replace('_', ' '))}")
    windows = sorted({entry["query"]["days"] for entry in notes.searches})
    if windows:
        lines.append("- **Search windows** " + ", ".join(f"{days} days" for days in windows))
    lines.extend(f"- {escape_markdown(note)}" for note in notes.limitations)
    for exchange in notes.exchanges:
        for question, answer in zip(exchange.questions, exchange.answers, strict=True):
            lines.extend([f"- **Question** {escape_markdown(question)}", f"  **Answer** {escape_markdown(answer)}"])
    return "\n".join(lines) + "\n"


def render_export(store: EvidenceStore, run_id: str, format_name: str) -> str:
    brief = _report(store, run_id)
    if format_name == "json":
        return brief.model_dump_json(indent=2) + "\n"
    if format_name == "md":
        return render_markdown(brief)
    raise ReportUnavailable("invalid_export_format")


def finding_evidence(store: EvidenceStore, run_id: str, finding_id: str) -> dict:
    brief = _report(store, run_id)
    finding = next((item for item in brief.insights if item.id == finding_id), None)
    if finding is None:
        raise ReportUnavailable("finding_not_found")
    allowed = set(finding.posting_ids)
    postings = []
    for posting, review in store.accepted(run_id):
        if posting.posting_id not in allowed:
            continue
        row = {
            "posting_id": posting.posting_id, "title": posting.title, "employer": posting.employer,
            "posted_at": posting.posted_at, "url": safe_source_url(posting.url),
        }
        if finding_id.startswith("pay_"):
            pay = observe_pay(posting, review, brief.scope.country)
            row["pay"] = {
                "disclosed": pay.disclosed, "currency": pay.currency, "annual_midpoint": pay.annual,
                "source": pay.source, "assumed_full_time_hours": pay.assumed_hours,
                "exclusion_reason": pay.reason,
            }
        elif finding_id.startswith("skill_"):
            row["verified_skills"] = [
                {"label": item.label, "requirement": item.requirement} for item in review.skills
            ]
        postings.append(row)
    return {"run_id": run_id, "finding": finding.model_dump(mode="json"), "postings": postings}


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
