"""A separately authored project memo. No inherited access to runs or the private board."""

import hashlib
import json
import secrets
import sqlite3
from contextlib import closing
from time import time
from typing import Annotated, Literal
from uuid import UUID, uuid4

from pydantic import Field, StringConstraints, field_validator

from . import policy
from .contracts import Contract
from .shared import Accounts, SharedError

SCHEMA = """
CREATE TABLE IF NOT EXISTS decisions (
    project TEXT PRIMARY KEY, rev INTEGER NOT NULL, version INTEGER NOT NULL,
    heading TEXT NOT NULL, sections TEXT NOT NULL, status TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS members (
    project TEXT, account TEXT, role TEXT NOT NULL, stamp TEXT NOT NULL, PRIMARY KEY(project,account));
CREATE INDEX IF NOT EXISTS member_lookup ON members(account);
CREATE TABLE IF NOT EXISTS review_links (
    id TEXT PRIMARY KEY, project TEXT NOT NULL, account TEXT NOT NULL, stamp TEXT NOT NULL,
    digest TEXT NOT NULL UNIQUE, expires INTEGER NOT NULL, version INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS link_project ON review_links(project);
CREATE TABLE IF NOT EXISTS discussion (
    project TEXT, rev INTEGER, version INTEGER NOT NULL, author TEXT NOT NULL, created INTEGER NOT NULL,
    event TEXT NOT NULL, section INTEGER, message TEXT, PRIMARY KEY(project,rev));
"""

Account = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_-]{2,39}$")]
Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=800)]


class Change(Contract):
    revision: int = Field(strict=True, ge=0)


class Publish(Change):
    action: Literal["publish"]
    heading: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    sections: list[Line] = Field(min_length=1, max_length=8)
    approved: Literal[True]

    @field_validator("approved", mode="before")
    @classmethod
    def explicit(cls, value):
        if value is not True:
            raise ValueError("Confirm that the memo is cleared for its recipients.")
        return value


class Member(Change):
    action: Literal["member"]
    account: Account
    role: Literal["editor", "viewer", "remove"]


class Comment(Change):
    action: Literal["comment"]
    section: int = Field(strict=True, ge=1, le=8)
    message: Line


class Decide(Change):
    action: Literal["decide"]
    status: Literal["open", "changes_requested", "approved"]


class Issue(Change):
    action: Literal["issue"]
    account: Account
    hours: int = Field(strict=True, ge=1, le=168)


class Revoke(Change):
    action: Literal["revoke"]
    link: UUID


class Access(Contract):
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")


Action = Annotated[Publish | Member | Comment | Decide | Issue | Revoke, Field(discriminator="action")]


def revoke_all(db, project):
    db.execute("DELETE FROM members WHERE project=?", (project,))
    db.execute("DELETE FROM review_links WHERE project=?", (project,))


def _deny():
    raise SharedError("project_not_found", 404)


def _hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class Collaboration:
    def __init__(self, projects, accounts: Accounts | None, enabled: bool):
        self.path = projects.path
        self.accounts = accounts
        self.enabled = enabled and accounts is not None

    def _stamp(self, owner, user):
        if not self.enabled:
            _deny()
        with self.accounts.connect() as db:
            ids = dict(db.execute("SELECT name,access_digest FROM accounts "
                                  "WHERE enabled=1 AND name IN (?,?)", (owner, user)))
        if len(ids) != 2:
            _deny()
        # Key rotation invalidates previously granted authority on either side.
        return _hash(ids[owner] + ":" + ids[user])

    def _role(self, db, project, user):
        row = db.execute("SELECT owner,json_extract(data,'$.source') FROM projects "
                         "WHERE id=? AND json_extract(data,'$.archived')=0", (project,)).fetchone()
        if not row or (not policy.OFFLINE_TESTS and row[1] != "live"):
            _deny()
        owner = row[0]
        if user == owner:
            return "owner", owner
        grant = db.execute("SELECT role,stamp FROM members WHERE project=? AND account=?",
                           (project, user)).fetchone()
        if not grant or grant[1] != self._stamp(owner, user):
            _deny()
        return grant[0], owner

    def inbox(self, user):
        items = []
        if self.enabled:
            with closing(sqlite3.connect(self.path)) as db:
                for ident, heading in db.execute(
                    "SELECT m.project,d.heading FROM members m JOIN decisions d ON d.project=m.project "
                    "WHERE m.account=? ORDER BY d.heading", (user,)
                ):
                    try:
                        role, _ = self._role(db, ident, user)
                    except SharedError:
                        continue
                    items.append({"id": ident, "heading": heading, "role": role})
        return items

    def redeem(self, user, access: Access):
        if not self.enabled:
            _deny()
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute(
                "SELECT p.owner,l.stamp,l.expires,d.heading,d.sections,d.status,d.version "
                "FROM review_links l JOIN decisions d ON l.project=d.project AND l.version=d.version "
                "JOIN projects p ON p.id=l.project WHERE l.digest=? AND l.account=? "
                "AND json_extract(p.data,'$.archived')=0 AND (json_extract(p.data,'$.source')='live' OR ?)",
                (_hash(access.token), user, policy.OFFLINE_TESTS),
            ).fetchone()
            if not row or row[2] <= time() or self._stamp(row[0], user) != row[1]:
                _deny()
            return {"expires": row[2], "heading": row[3], "sections": json.loads(row[4]),
                    "status": row[5], "version": row[6]}

    def board(self, user, ident, change=None):
        key = str(ident)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("BEGIN IMMEDIATE" if change else "BEGIN")
            role, owner = self._role(db, key, user)
            current = db.execute("SELECT * FROM decisions WHERE project=?", (key,)).fetchone()
            rev, version, heading, sections, status = tuple(current)[1:] if current else (0, 0, "", "[]", "open")
            sections = json.loads(sections)
            secret = None
            now = int(time())
            if change:
                if role != "owner" and (role != "editor" or not isinstance(change, (Comment, Decide))):
                    raise SharedError("review_read_only", 403)
                if rev != change.revision:
                    raise SharedError("project_changed", 409)
                if not version and not isinstance(change, Publish):
                    raise SharedError("memo_required", 409)
                rev += 1
                message = section = None
                if isinstance(change, Publish):
                    heading, sections, status = change.heading, change.sections, "open"
                    version += 1
                    # Explicitly reauthorize every audience for a replacement memo.
                    revoke_all(db, key)
                    event = "Memo published"
                elif isinstance(change, Comment):
                    if change.section > len(sections):
                        raise SharedError("citation_changed", 409)
                    section, message, event = change.section, change.message, "Comment"
                elif isinstance(change, Decide):
                    status = change.status
                    event = "Decision · " + status.replace("_", " ")
                elif isinstance(change, Member):
                    if not self.enabled or change.account == owner:
                        _deny()
                    args = (key, change.account)
                    db.execute("DELETE FROM review_links WHERE project=? AND account=?", args)
                    db.execute("DELETE FROM members WHERE project=? AND account=?", args)
                    if change.role != "remove":
                        if db.execute("SELECT count(*) FROM members WHERE project=?", (key,)).fetchone()[0] >= 25:
                            raise SharedError("review_limit", 409)
                        db.execute("INSERT INTO members VALUES(?,?,?,?)",
                                   (*args, change.role, self._stamp(owner, change.account)))
                    event = f"Access · {change.account} · {change.role}"
                elif isinstance(change, Issue):
                    stamp = self._stamp(owner, change.account)
                    db.execute("DELETE FROM review_links WHERE project=? AND expires<=?", (key, now))
                    if db.execute("SELECT count(*) FROM review_links WHERE project=?", (key,)).fetchone()[0] >= 25:
                        raise SharedError("review_limit", 409)
                    secret = secrets.token_urlsafe(32)
                    db.execute("INSERT INTO review_links VALUES(?,?,?,?,?,?,?)",
                               (str(uuid4()), key, change.account, stamp, _hash(secret),
                                now + change.hours * 3600, version))
                    event = "Link issued · " + change.account
                elif isinstance(change, Revoke):
                    if not db.execute("DELETE FROM review_links WHERE id=? AND project=?",
                                      (str(change.link), key)).rowcount:
                        _deny()
                    event = "Link revoked"
                else:
                    _deny()
                db.execute("INSERT OR REPLACE INTO decisions VALUES(?,?,?,?,?,?)",
                           (key, rev, version, heading, json.dumps(sections), status))
                db.execute("INSERT INTO discussion VALUES(?,?,?,?,?,?,?,?)",
                           (key, rev, version, user, now, event, section, message))
            owner_view = role == "owner"
            events = db.execute(
                "SELECT rev,version,author,created,event,section,message FROM discussion "
                "WHERE project=? AND (? OR (version=? AND (event='Comment' OR event LIKE 'Decision%'))) "
                "ORDER BY rev DESC LIMIT 100", (key, owner_view, version))
            result = {"role": role, "enabled": self.enabled, "revision": rev, "version": version,
                      "heading": heading, "sections": sections, "status": status,
                      "events": [dict(e) for e in events], "members": [], "links": [], "token": secret}
            if owner_view:
                result["members"] = [dict(r) for r in db.execute(
                    "SELECT account,role FROM members WHERE project=? ORDER BY account", (key,))]
                result["links"] = [dict(r) for r in db.execute(
                    "SELECT id,account,expires FROM review_links WHERE project=? AND expires>?", (key, now))]
            return result
