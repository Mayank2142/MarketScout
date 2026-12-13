"""Private project metadata. Evidence stays in its original, policy-checked store."""
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Annotated
from uuid import UUID, uuid4

from pydantic import Field, StrictBool, StringConstraints

from . import policy
from .collaboration import SCHEMA, revoke_all
from .contracts import Contract, PublishedBrief
from .run_journal import Source
from .shared import SharedError

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Details(Contract):
    name: Name
    role: str = Field(default="", max_length=120)
    goal: str = Field(default="", max_length=500)
    notes: str = Field(default="", max_length=5000)


class NewProject(Details):
    source: Source


class Revision(Contract):
    revision: int = Field(strict=True, ge=1)


class Edit(Revision):
    name: Name | None = None
    role: str | None = Field(default=None, max_length=120)
    goal: str | None = Field(default=None, max_length=500)
    notes: str | None = Field(default=None, max_length=5000)
    archived: StrictBool | None = None


class LinkRun(Revision):
    run_id: UUID


class Pin(LinkRun):
    finding_id: str = Field(min_length=1, max_length=160)
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    pinned: StrictBool


class Market(Contract):
    run_id: UUID
    pins: dict[str, str] = Field(default_factory=dict)


class Project(NewProject, Revision):
    id: UUID
    archived: bool = False
    markets: list[Market] = Field(default_factory=list)

    def market(self, run_id: UUID) -> Market:
        for item in self.markets:
            if item.run_id == run_id:
                return item
        raise SharedError("run_not_found", 404)

    def pin(self, body: Pin, brief: PublishedBrief) -> None:
        market = self.market(body.run_id)
        if body.pinned:
            finding = next((f for f in brief.insights if f.id == body.finding_id), None)
            if not finding or not finding.posting_ids or not finding.reference or (
                finding.reference.content_digest != body.digest
            ):
                raise SharedError("citation_changed", 409)
            if len(market.pins) >= 20 and body.finding_id not in market.pins:
                raise SharedError("pin_limit", 409)
            market.pins[body.finding_id] = body.digest
        else:
            market.pins.pop(body.finding_id, None)


class Projects:
    def __init__(self, path: Path):
        self.path = path
        with closing(sqlite3.connect(path)) as db, db:
            db.executescript(SCHEMA)
            db.execute("""CREATE TABLE IF NOT EXISTS projects (
                owner TEXT NOT NULL, id TEXT NOT NULL, revision INTEGER NOT NULL,
                touched INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(owner,id))""")

    def create(self, owner: str, body: NewProject) -> Project:
        if not policy.OFFLINE_TESTS and body.source != "live":
            raise SharedError("source_policy_denied", 403)
        item = Project(**body.model_dump(), id=uuid4(), revision=1)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            count = db.execute("SELECT count(*) FROM projects WHERE owner=?", (owner,)).fetchone()[0]
            if count >= 100:
                raise SharedError("project_limit", 409)
            db.execute(
                "INSERT INTO projects VALUES (?,?,1,(SELECT coalesce(max(touched),0)+1 FROM projects),?)",
                (owner, str(item.id), item.model_dump_json()),
            )
        return item

    def list_all(self, owner: str) -> list[Project]:
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("SELECT data FROM projects WHERE owner=? ORDER BY touched DESC", (owner,))
            items = [Project.model_validate_json(row[0]) for row in rows]
            return [item for item in items if policy.OFFLINE_TESTS or item.source == "live"]

    def get(self, owner: str, ident: UUID, revision: int | None = None) -> Project:
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT data FROM projects WHERE owner=? AND id=?", (owner, str(ident))).fetchone()
        if row is None:
            raise SharedError("project_not_found", 404)
        item = Project.model_validate_json(row[0])
        if not policy.OFFLINE_TESTS and item.source != "live":
            raise SharedError("project_not_found", 404)
        if revision is not None and item.revision != revision:
            raise SharedError("project_changed", 409)
        return item

    def touch(self, owner: str, ident: UUID) -> None:
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute(
                "UPDATE projects SET touched=(SELECT max(touched)+1 FROM projects) WHERE owner=? AND id=?",
                (owner, str(ident)),
            )

    def save(self, owner: str, item: Project) -> Project:
        updated = item.model_copy(update={"revision": item.revision + 1})
        with closing(sqlite3.connect(self.path)) as db, db:
            result = db.execute(
                """UPDATE projects SET revision=?,data=?,touched=(SELECT max(touched)+1 FROM projects)
                WHERE owner=? AND id=? AND revision=?""",
                (updated.revision, updated.model_dump_json(), owner, str(item.id), item.revision),
            )
            if not result.rowcount:
                raise SharedError("project_changed", 409)
            if item.archived:
                revoke_all(db, str(item.id))
        return updated
