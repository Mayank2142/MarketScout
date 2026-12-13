"""Resolve a catalog request without provider calls. Only the approved plan can be executed."""
import json
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID, uuid5

from pydantic import Field, StrictBool, StringConstraints

from .config import Limits
from .contracts import Contract, HiringRequest
from .evidence import fingerprint
from .india import CITY_NAMES, ROLES, title_key
from .run_journal import CAPS, RunJournal, Source
from .search import propose_search
from .shared import SharedError

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class BatchRequest(Contract):
    batch_id: UUID
    role: Name
    cities: list[Name] = Field(min_length=1, max_length=3)
    days: int = Field(default=30, ge=1, le=90, strict=True)


class Approval(BatchRequest):
    approved: StrictBool
    digest: str = Field(pattern="^[a-f0-9]{64}$")


def preview(source: Source, body: BatchRequest) -> dict:
    role = ROLES.get(title_key(body.role))
    cities = [CITY_NAMES.get(name.casefold()) for name in body.cities]
    if not role or None in cities or len(set(cities)) != len(cities):
        raise SharedError("invalid_batch", 422)
    children = []
    for city in cities:
        scope = HiringRequest(role=role.title, location=city, country="in", currency="INR", days=body.days)
        plan = propose_search(scope, Limits().target)
        children.append({
            "id": str(uuid5(body.batch_id, source + ":" + city)),
            "request": f"{role.title}, {city}, India, INR, past {body.days} days",
            "plan": plan.model_dump(mode="json"),
        })
    size = len(children)
    spec = {
        "id": str(body.batch_id), "source": source, "children": children,
        "per_city": {k: n // size for k, n in CAPS.items()},
        "maximum": {k: n // size * size for k, n in CAPS.items()},
    }
    return {**spec, "digest": fingerprint(spec)}


def allowance(journal: RunJournal, owner: str, source: Source) -> dict:
    config = journal.shared
    day = datetime.now(UTC).date().isoformat()
    with journal.connect() as db:
        total, mine = db.execute(
            "SELECT count(*),coalesce(sum(owner=?),0) FROM dispatch WHERE state='queued'", (owner,),
        ).fetchone()
        remaining = {"slots": max(0, min(10-total, 3-mine)), "runs": None, "jobs": None, "model": None}
        if config:
            used = dict(db.execute("SELECT category,used FROM daily_usage WHERE account=? AND day=?", (owner, day)))
            remaining["runs"] = max(0, config.runs_per_day-used.get("run", 0))
            if source == "live":
                remaining["runs"] = min(remaining["runs"], max(0, config.live_runs_per_day-used.get("live_run", 0)))
                spent = dict(db.execute("SELECT service,used FROM workspace_provider_usage WHERE day=?", (day,)))
                for kind, cap in (("jobs", config.jobs_calls_per_day), ("model", config.model_calls_per_day)):
                    remaining[kind] = max(0, cap-spent.get(kind, 0))
        return remaining


def list_queue(journal: RunJournal, owner: str, source: Source) -> dict:
    with journal.connect() as db:
        batches = []
        for row in db.execute("SELECT preview FROM batches WHERE owner=? AND source=? ORDER BY created DESC LIMIT 10",
                              (owner, source)):
            batch = json.loads(row["preview"])
            spent = {"jobs": 0, "model": 0}
            for child in batch["children"]:
                result = journal.row((source, child["id"]), db)
                for kind in spent:
                    spent[kind] += result[kind]
                child.update({k: result[k] for k in ("state", "error", "jobs", "model", "uncertain")})
            batch["remaining"] = {k: batch["maximum"][k]-n for k, n in spent.items()}
            batches.append(batch)
        singles = [dict(row) for row in db.execute(
            """SELECT run_id,state,error,uncertain,jobs,model FROM dispatch WHERE source=? AND owner=?
               AND parent IS NULL AND state IN ('queued','running','cancelling','failed','waiting_input')
               ORDER BY state IN ('queued','running','cancelling') DESC,enqueued DESC LIMIT 15""", (source, owner))]
    return {"batches": batches, "runs": singles, "allowance": allowance(journal, owner, source)}
