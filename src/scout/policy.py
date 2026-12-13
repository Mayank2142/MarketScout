"""Server-owned evidence permissions. Stored metadata can restrict, never grant, access."""

import os
from dataclasses import dataclass

from dotenv import load_dotenv

from .contracts import MarketBrief

# The application has no setting or HTTP switch to enable test sources.
OFFLINE_TESTS = False


class ReportUnavailable(ValueError):
    """A safe export, source or evidence error."""


@dataclass(frozen=True)
class SourcePolicy:
    revision: str
    purpose: str
    attribution: str
    retention: str
    permissions: frozenset[str]

    def permits(self, action: str) -> bool:
        return action in self.permissions

    def require(self, action: str) -> None:
        if not self.permits(action):
            raise ReportUnavailable("source_policy_denied")


_PRIVATE = frozenset({"read", "store", "evidence", "export", "compare", "answer", "manual_search"})
FIXTURE = SourcePolicy(
    "fixture-v1", "synthetic evaluation", "Synthetic fixture data",
    "Local until removed by operator. Remove copies and derivatives with the source.",
    _PRIVATE | {"embed", "redistribute", "quote", "schedule_fixture"},
)
ADZUNA = SourcePolicy(
    "adzuna-research-v1", "private personal research", "The Adzuna API",
    "Private local storage only while permitted. Remove on purpose end or withdrawal.",
    _PRIVATE,
)
# Explicitly isolated load harness. It exercises the live queue without real provider data.
PILOT = SourcePolicy(
    "pilot-v1", "synthetic load testing", "Pilot synthetic provider",
    FIXTURE.retention, _PRIVATE,
)
_RULES = {
    ("fixture", "FixtureJobs"): FIXTURE,
    ("fixture", "Synthetic holdout"): FIXTURE,
    ("live", "Adzuna"): ADZUNA,
    ("live", "Pilot synthetic provider"): PILOT,
}


def source_policy(source: str, provider: str) -> SourcePolicy:
    if not OFFLINE_TESTS and (source, provider) != ("live", "Adzuna"):
        raise ReportUnavailable("source_policy_denied")
    if not isinstance(provider, str):
        raise ReportUnavailable("source_policy_denied")
    policy = _RULES.get((source, provider))
    if policy is None:
        raise ReportUnavailable("source_policy_denied")
    return policy


def model_transfer_allowed(policy: SourcePolicy) -> bool:
    # Only the operator can attest clearance. Keys and per-question consent are insufficient.
    load_dotenv()
    return policy is ADZUNA and os.getenv("SCOUT_ADZUNA_MODEL_TRANSFER") == "1"


def check_origin(source: str, provider: str, manifest: dict) -> SourcePolicy:
    if "revoked_utc" in manifest:
        raise ReportUnavailable("run_not_found")
    policy = source_policy(source, provider)
    mode = "fixture" if source == "fixture" else "live_intake"
    for field, expected in (("mode", mode), ("provider", provider), ("policy_version", policy.revision)):
        if field in manifest and manifest[field] != expected:
            raise ReportUnavailable("source_policy_denied")
    policy.require("read")
    return policy


def check_report(
    brief: MarketBrief, action: str, *, source: str | None = None, manifest: dict | None = None,
) -> SourcePolicy:
    notes = brief.run_notes
    actual = "fixture" if notes.fixture else "live"
    if source is not None and actual != source:
        raise ReportUnavailable("run_not_found")
    policy = check_origin(actual, notes.provider, manifest or {})
    if notes.versions.data_policy not in {"unknown", policy.revision}:
        raise ReportUnavailable("source_policy_denied")
    if (manifest is not None and notes.versions.data_policy != "unknown"
            and manifest.get("policy_version") != notes.versions.data_policy):
        raise ReportUnavailable("source_policy_denied")
    policy.require(action)
    return policy
