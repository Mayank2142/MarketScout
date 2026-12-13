"""Read owner-scoped pages of saved briefs and pending clarifications."""

import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from langgraph.checkpoint.sqlite import SqliteSaver
from pydantic import ValidationError

from .contracts import Contract
from .evidence import EvidenceStore, serialize
from .policy import ReportUnavailable, check_origin
from .service import ServiceError


class LibraryItem(Contract):
    run_id: UUID
    created_utc: str
    as_of_utc: str | None
    role: str
    location: str
    status: Literal["complete", "partial", "waiting_input"]
    accepted_ads: int | None


class LibraryPage(Contract):
    items: list[LibraryItem]
    next_cursor: str | None = None


def _cursor(value: str | None) -> tuple[str, str]:
    if value is None:
        return "", ""
    created, separator, run_id = value.partition("|")
    try:
        parsed = datetime.fromisoformat(created)
        if not separator or parsed.utcoffset() != UTC.utcoffset(parsed):
            raise ValueError
        return parsed.astimezone(UTC).isoformat(timespec="seconds"), str(UUID(run_id))
    except ValueError:
        raise ServiceError("invalid_input") from None


def _page(items: list[LibraryItem], limit: int) -> LibraryPage:
    if len(items) > limit:
        last = items[limit - 1]
        return LibraryPage(items=items[:limit], next_cursor=f"{last.created_utc}|{last.run_id}")
    return LibraryPage(items=items)


def _partition(db: sqlite3.Connection, source: str) -> None:
    def visible(raw, provider, fixture, revision):
        try:
            manifest = json.loads(raw)
            if not isinstance(manifest, dict) or fixture != (source == "fixture"):
                return False
            policy = check_origin(source, provider, manifest)
            return revision in (None, "unknown") or revision == policy.revision == manifest.get("policy_version")
        except (ReportUnavailable, ValueError, TypeError):
            return False

    db.create_function("source_visible", 4, visible, deterministic=True)


def list_briefs(
    store: EvidenceStore | None, *, query: str, limit: int, before: str | None,
    owned_runs: list[str] | None = None, source: str,
) -> LibraryPage:
    created, ident = _cursor(before)
    if store is None or owned_runs == []:
        return LibraryPage(items=[])
    with store.connect() as db:
        _partition(db, source)
        db.create_function("fold", 1, lambda value: str(value or "").casefold(), deterministic=True)
        rows = db.execute(
            """
            WITH valid AS (
                SELECT run_id, created_utc, manifest_json, CASE WHEN json_valid(brief_json) THEN brief_json END AS brief
                FROM runs
                WHERE brief_json IS NOT NULL
                  AND (:created = '' OR (created_utc, run_id) < (:created, :id))
                  AND (:owned IS NULL OR run_id IN (SELECT value FROM json_each(:owned)))
            ), summaries AS (
                SELECT run_id, created_utc, json_extract(brief, '$.run_notes.as_of_utc') AS as_of_utc,
                       json_extract(brief, '$.scope.role') AS role,
                       json_extract(brief, '$.scope.location') AS location,
                       json_extract(brief, '$.status') AS status,
                       json_extract(brief, '$.run_notes.accepted_ads') AS accepted_ads
                FROM valid
                WHERE json_extract(brief, '$.run_id') = run_id
                  AND source_visible(manifest_json, json_extract(brief, '$.run_notes.provider'),
                                     json_extract(brief, '$.run_notes.fixture'),
                                     json_extract(brief, '$.run_notes.versions.data_policy'))
            )
            SELECT * FROM summaries
            WHERE status IN ('complete', 'partial') AND typeof(role) = 'text'
              AND typeof(location) = 'text' AND typeof(as_of_utc) = 'text'
              AND typeof(accepted_ads) = 'integer' AND accepted_ads >= 0
              AND instr(fold(role || ' ' || location || ' ' || run_id), :query) > 0
            ORDER BY created_utc DESC, run_id DESC
            LIMIT :limit
            """,
            {
                "created": created, "id": ident, "query": query.strip().casefold(),
                "owned": serialize(owned_runs) if owned_runs is not None else None, "limit": limit + 1,
            },
        ).fetchall()
    try:
        items = [LibraryItem.model_validate(dict(row)) for row in rows]
    except ValidationError:
        raise ServiceError("invalid_saved_brief") from None
    return _page(items, limit)


def list_needs_input(
    store: EvidenceStore | None, checkpoint_path: Path, *, query: str, limit: int,
    before: str | None, owned_runs: list[str] | None = None, source: str,
) -> LibraryPage:
    created, ident = _cursor(before)
    if store is None or owned_runs == [] or not checkpoint_path.is_file():
        return LibraryPage(items=[])
    needle = query.strip().casefold()
    uri = checkpoint_path.resolve().as_uri() + "?mode=ro"
    with store.connect() as db, closing(sqlite3.connect(uri, uri=True, timeout=5)) as checkpoints:
        _partition(db, source)
        if checkpoints.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN ('checkpoints','writes')",
        ).fetchone()[0] != 2:
            # The worker may have opened a new file before the first checkpoint.
            return LibraryPage(items=[])
        saver = SqliteSaver(checkpoints)
        candidates = db.execute(
            """
            SELECT run_id, created_utc FROM runs
            WHERE brief_json IS NULL
              AND CASE WHEN json_valid(manifest_json) THEN
                  source_visible(manifest_json, json_extract(manifest_json, '$.provider'),
                                 json_extract(manifest_json, '$.mode') = 'fixture', NULL) END
              AND (:created = '' OR (created_utc, run_id) < (:created, :run_id))
              AND (:owned IS NULL OR run_id IN (SELECT value FROM json_each(:owned)))
            ORDER BY created_utc DESC, run_id DESC
            """,
            {"created": created, "run_id": ident,
             "owned": serialize(owned_runs) if owned_runs is not None else None},
        )
        items = []
        for run_id, created_utc in candidates:
            checkpoint = saver.get_tuple({"configurable": {"thread_id": run_id}})
            if checkpoint is None or not any(
                channel == "__interrupt__" for _, channel, _ in checkpoint.pending_writes or []
            ):
                continue
            state = checkpoint.checkpoint["channel_values"]
            if state.get("status") != "waiting_input":
                continue
            scope = state.get("scope") or {}
            raw = " ".join(state.get("raw_request", "").split())
            role = scope.get("role") or raw[:180] or "Hiring request"
            place = scope.get("location") or ""
            if needle not in f"{role} {place} {raw} {run_id}".casefold():
                continue
            items.append(LibraryItem(
                run_id=run_id, created_utc=created_utc, as_of_utc=None, role=role,
                location=place, status="waiting_input", accepted_ads=None,
            ))
            if len(items) > limit:
                break
    return _page(items, limit)
