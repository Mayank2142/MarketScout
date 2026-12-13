"""Private, expiring editor drafts and read-only views of attached market cohorts."""
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal
from uuid import UUID, uuid4

from pydantic import Field, field_validator

from .contracts import Contract, WorkMode
from .grounding import _work_mode_rejection
from .retrieval.search import _INSTRUCTION, Sample, project
from .shared import SharedError


class Document(Contract):
    text: str = Field(min_length=1, max_length=12000)
    role_brief: str = Field(default="", max_length=6000)
    intake: str = Field(default="", max_length=6000)
    memo: str = Field(default="", max_length=6000)

    @field_validator("text")
    @classmethod
    def has_content(cls, value):
        if not value.strip():
            raise ValueError("Empty description")
        return value


class SaveDocument(Contract):
    document: Document
    days: Literal[7, 30]
    version: UUID | None


class SavedDocument(Contract):
    document: Document
    version: UUID
    expires: int


class Drafts:
    """One versioned private copy per project, independent of run and evidence storage."""

    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS studio_drafts (
                owner TEXT NOT NULL, project TEXT NOT NULL, version TEXT NOT NULL,
                expires INTEGER NOT NULL, content TEXT NOT NULL, PRIMARY KEY(owner,project))""")
            db.execute("DELETE FROM studio_drafts WHERE expires <= ?", (int(time.time()),))

    def access(self, owner: str, project_id: UUID, *, save: SaveDocument | None = None,
               delete: UUID | None = None) -> SavedDocument | None:
        key = (owner, str(project_id))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            db.execute("DELETE FROM studio_drafts WHERE expires <= ?", (now,))
            row = db.execute(
                "SELECT version,expires,content FROM studio_drafts WHERE owner=? AND project=?", key,
            ).fetchone()
            version = UUID(row[0]) if row else None
            if save is None and delete is None:
                if not row:
                    return None
                return SavedDocument(version=version, expires=row[1], document=Document.model_validate_json(row[2]))
            if version != (save.version if save else delete):
                raise SharedError("draft_changed", 409)
            if delete:
                db.execute("DELETE FROM studio_drafts WHERE owner=? AND project=?", key)
                return None
            saved = SavedDocument(version=uuid4(), expires=now + save.days * 86400, document=save.document)
            db.execute("INSERT OR REPLACE INTO studio_drafts VALUES (?,?,?,?,?)",
                       (*key, str(saved.version), saved.expires, saved.document.model_dump_json()))
            return saved


class Observation(Contract):
    id: str
    text: bool
    mode: WorkMode | None
    skills: dict[str, str]


class Cohort(Contract):
    digest: str
    observations: list[Observation]


def cohort(sample: Sample) -> Cohort:
    sample.policy.require("compare")
    brief = sample.brief
    observed = next((f for f in brief.insights if f.id == "observed_postings"), None)
    ids = {p.posting_id for p, _ in sample.rows}
    if (not observed or not observed.reference or ids != set(observed.posting_ids)
            or len(ids) != len(sample.rows) or len(ids) != brief.run_notes.accepted_ads
            or any(p.posting_id != r.posting_id or not r.relevant for p, r in sample.rows)):
        raise SharedError("incomplete_cohort", 409)
    by_id = {}
    for posting, _ in sample.rows:
        safe = not _INSTRUCTION.search(posting.description)
        modes = [m for m in ("remote", "hybrid", "onsite")
                 if safe and not _work_mode_rejection(posting, brief.scope, m)]
        by_id[posting.posting_id] = Observation(
            id=posting.posting_id, text=bool(safe and posting.description.strip()),
            mode=modes[0] if len(modes) == 1 else None, skills={},
        )
    try:
        units = project(sample)
    except OverflowError:
        raise SharedError("incomplete_cohort", 409) from None
    for unit in units:
        if unit.posting and by_id[unit.posting].text:
            skills = by_id[unit.posting].skills
            if skills.get(unit.skill, unit.polarity) != unit.polarity:
                skills[unit.skill] = "conflict"
            else:
                skills[unit.skill] = unit.polarity
    return Cohort(digest=observed.reference.content_digest, observations=list(by_id.values()))
