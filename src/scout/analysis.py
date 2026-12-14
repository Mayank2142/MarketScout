"""Bounded model review of postings with deterministic evidence verification."""

import json
from dataclasses import dataclass
from typing import TypedDict

from langgraph.types import Overwrite, Send

from .config import Limits
from .contracts import Extraction, HiringRequest, Posting
from .evidence import EvidenceStore, fingerprint
from .grounding import SKILL_STRENGTH, contains, ground, normalized, pre_extract_skills
from .india import ROLES, title_key
from .models import ModelCallable, ModelError
from .salary import explicit_pay
from .state import ScoutState

_SNIPPET_CHARS = 850


@dataclass(frozen=True)
class ReviewItem:
    posting: Posting
    input_fields: dict


class ReviewTask(TypedDict):
    run_id: str
    scope: dict
    posting_ids: list[str]


def _posting_input(posting: Posting, country: str) -> dict:
    description = posting.description[:_SNIPPET_CHARS]
    return {
        "posting_id": posting.posting_id,
        "title": posting.title[:160],
        "employer": (posting.employer or "")[:100],
        "posted_at": (posting.posted_at or "")[:40],
        "description": description,
        "known_skills": [item.label for item in pre_extract_skills(description)[:8]],
        "has_pay_cue": explicit_pay(description, country) is not None,
    }


def _payload(scope: HiringRequest, items: list[ReviewItem], *, repair: bool) -> dict:
    return {
        "scope": scope.model_dump(mode="json"),
        "postings": [item.input_fields for item in items],
        "repair_missing_or_invalid": repair,
    }


def review_batches(
    postings: list[Posting], scope: HiringRequest, limits: Limits,
) -> tuple[list[list[ReviewItem]], list[str]]:
    groups: list[list[ReviewItem]] = []
    oversized: list[str] = []
    batch: list[ReviewItem] = []

    def fits(items: list[ReviewItem]) -> bool:
        # ASCII-escaped JSON length is a conservative input-size bound before prompt overhead.
        return len(json.dumps(_payload(scope, items, repair=False), ensure_ascii=True)) <= (
            limits.batch_chars
        )

    for posting in postings:
        item = ReviewItem(posting, _posting_input(posting, scope.country))
        if not fits([item]):
            item = ReviewItem(posting, {
                "posting_id": posting.posting_id, "title": posting.title[:160],
                "description": posting.description[:min(120, limits.batch_chars // 8)],
            })
        if not fits([item]):
            oversized.append(posting.posting_id)
            continue
        if len(batch) >= limits.batch_size or not fits([*batch, item]):
            groups.append(batch)
            batch = []
        batch.append(item)
    if batch:
        groups.append(batch)
    return groups, oversized


def verified_records(payload: object, expected: set[str]) -> dict[str, Extraction]:
    if not isinstance(payload, dict) or not isinstance(payload.get("records"), list):
        return {}
    records: dict[str, Extraction] = {}
    seen = set()
    for raw in payload["records"]:
        if not isinstance(raw, dict):
            continue
        posting_id = raw.get("posting_id")
        if not isinstance(posting_id, str) or posting_id not in expected:
            continue
        if posting_id in seen:
            records.pop(posting_id, None)
            continue
        seen.add(posting_id)
        try:
            records[posting_id] = Extraction.model_validate(raw, strict=True)
        except ValueError:
            continue
    return records


def ground_review(record: Extraction, posting: Posting, country: str,
                  rejected: dict[str, int] | None = None) -> Extraction:
    if not record.relevant:
        return Extraction(posting_id=posting.posting_id, relevant=False)
    checked = ground(record, posting, rejected)
    skills = {item.label: item for item in pre_extract_skills(posting.description, posting.title)}
    for item in checked.skills:
        before = skills.get(item.label)
        if before is None or SKILL_STRENGTH[item.requirement] > SKILL_STRENGTH[before.requirement]:
            skills[item.label] = item
    # Use the full matched claim to avoid converting a quoted range endpoint into a fixed salary.
    match = explicit_pay(posting.description, country)
    return Extraction(
        posting_id=posting.posting_id,
        relevant=True,
        skills=[skills[name] for name in sorted(skills)],
        pay_quote=match[1] if match else None,
    )


def _other_occupation(scope: HiringRequest, ad: Posting) -> bool:
    """Veto obvious mismatches without requiring a literal title for model decisions."""
    expected = ROLES.get(title_key(scope.role))
    title = title_key(normalized(ad.title))
    observed = ROLES.get(title)
    if expected and observed and expected != observed:
        # A general product manager request can include a technical product manager.
        return not contains(title, title_key(expected.title))
    return (title.endswith((" recruiter", " recruitment consultant", " instructor", " trainer"))
            and contains(title, title_key(scope.role)))


def local_review(scope: HiringRequest, ad: Posting) -> Extraction:
    role = ROLES.get(title_key(scope.role))
    titles = (scope.role, role.title, *role.variants) if role else (scope.role,)
    observed = title_key(normalized(ad.title))
    relevant = not _other_occupation(scope, ad) and any(
        contains(observed, title_key(title)) for title in titles
    )
    return ground_review(Extraction(posting_id=ad.posting_id, relevant=relevant), ad, scope.country)


class AnalysisWorkflow:
    def __init__(self, store: EvidenceStore, adapter: ModelCallable | None, limits: Limits):
        self.store = store
        self.adapter = adapter
        self.limits = limits

    def _request(
        self, run_id: str, scope: HiringRequest, items: list[ReviewItem], *, repair: bool,
    ) -> dict[str, Extraction]:
        if self.adapter is None:
            return {item.posting.posting_id: local_review(scope, item.posting) for item in items}
        payload = _payload(scope, items, repair=repair)
        operation = f"model:review:{fingerprint(payload)}"
        attempts = self.store.calls(run_id, operation)
        expected = {item.posting.posting_id for item in items}
        for attempt in attempts:
            if attempt["outcome"] == "ok":
                return verified_records(json.loads(attempt["receipt_json"]), expected)
            if attempt["outcome"] == "error":
                return {}
        if len(attempts) >= 2:
            return {}
        key = f"{operation}:{len(attempts)}"
        if not self.store.begin_call(run_id, key, "model", self.limits.model_calls):
            return {}
        try:
            result = self.adapter(payload)
        except (ModelError, ValueError):
            self.store.finish_call(run_id, key, "error", {"code": "review_request_failed"})
            return {}

        verified = verified_records(result.payload, expected)
        by_id = {item.posting.posting_id: item.posting for item in items}
        rejections: dict[str, int] = {}
        grounded = {
            posting_id: (Extraction(posting_id=posting_id, relevant=False)
                         if _other_occupation(scope, by_id[posting_id])
                         else ground_review(record, by_id[posting_id], scope.country, rejections))
            for posting_id, record in verified.items()
        }
        self.store.finish_call(run_id, key, "ok", {
            "skill_rejections": rejections,
            "records": [grounded[posting_id].model_dump(mode="json") for posting_id in sorted(grounded)],
            "input_tokens": result.input_tokens,
            "output_tokens": result.output_tokens,
        })
        return grounded

    def prepare_wave(self, state: ScoutState) -> dict:
        run_id = state["run_id"]
        scope = HiringRequest.model_validate(state["scope"])
        page_ids = set(state["review_page_ids"])
        pending = [
            posting for posting, disposition in self.store.postings(run_id, ids=page_ids)
            if disposition == "candidate"
        ]
        accepted = self.store.dispositions(run_id).get("accepted", 0)
        groups, oversized = review_batches(pending, scope, self.limits)
        self.store.exclude(run_id, [
            (posting_id, "analysis_incomplete", "review_input_budget") for posting_id in oversized
        ])
        remaining = self.limits.accepted - accepted
        if remaining <= 0:
            self.store.exclude(run_id, [
                (item.posting.posting_id, "over_cap", "accepted_cap")
                for items in groups for item in items
            ])
            groups = []
        wave = groups[:state.get("review_workers", 1)]
        allowance = self.limits.model_calls - self.store.usage(run_id)["model_calls"]
        # A wave needs room for each primary call and one repair per batch.
        if len(wave) > 1 and (allowance < 2 * len(wave) or remaining < sum(map(len, wave))):
            wave = wave[:1]
        return {
            "stage": "review_postings", "review_results": Overwrite([]),
            "review_groups": [[item.posting.posting_id for item in items] for items in wave],
            "review_has_more": len(groups) > len(wave),
            "review_accepted_before": accepted,
        }

    @staticmethod
    def dispatch_wave(state: ScoutState) -> list[Send] | str:
        return [
            Send("review_batch", {
                "run_id": state["run_id"], "scope": state["scope"], "posting_ids": posting_ids,
            }) for posting_ids in state["review_groups"]
        ] or "advance_search"

    def review_batch(self, task: ReviewTask) -> dict:
        run_id = task["run_id"]
        scope = HiringRequest.model_validate(task["scope"])
        ids = set(task["posting_ids"])
        by_id = {posting.posting_id: posting for posting, _ in self.store.postings(run_id, ids=ids)}
        groups, oversized = review_batches([by_id[ident] for ident in task["posting_ids"]], scope, self.limits)
        if oversized or len(groups) != 1:
            raise RuntimeError("The saved review batch has a different layout.")
        items = groups[0]
        records = self._request(run_id, scope, items, repair=False)
        missing = [item for item in items if item.posting.posting_id not in records]
        if missing:
            records.update(self._request(run_id, scope, missing, repair=True))
        return {"review_results": [{key: record.model_dump(mode="json") for key, record in records.items()}]}

    def merge_wave(self, state: ScoutState) -> dict:
        run_id = state["run_id"]
        accepted = state["review_accepted_before"]
        by_id = {ident: Extraction.model_validate(raw)
                 for batch in state["review_results"] for ident, raw in batch.items()}
        pending_reason = (
            "review_call_budget"
            if self.store.usage(run_id)["model_calls"] >= self.limits.model_calls
            else "review_missing_or_invalid"
        )
        updates = []
        for posting_id in (ident for group in state["review_groups"] for ident in group):
            record = by_id.get(posting_id)
            if record is None:
                updates.append((posting_id, None, "analysis_incomplete", pending_reason))
            elif not record.relevant:
                updates.append((posting_id, record, "excluded", "role_irrelevant"))
            elif accepted < self.limits.accepted:
                updates.append((posting_id, record, "accepted", None))
                accepted += 1
            else:
                updates.append((posting_id, record, "over_cap", "accepted_cap"))
        self.store.save_analysis(run_id, updates)
        return {"stage": "review_postings"}
