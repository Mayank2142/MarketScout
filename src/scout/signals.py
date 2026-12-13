"""Read-only discovery on authorized evidence. No provider calls or report mutations."""

import math
import re
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median
from typing import Literal

from pydantic import Field

from .adzuna import safe_source_url
from .contracts import Contract, Posting
from .duplicates import review_pairs
from .evidence import fingerprint
from .grounding import canonical_skill, ground, normalized, pre_extract_skills
from .india import GROUPS, ROLES, title_key
from .policy import ReportUnavailable
from .shared import SharedError

VERSION = "signals-v1"
MIN_TEXT, MIN_PAIR = 15, 3


def neighbors(title):
    """Inverse catalog frequency reduces the influence of ubiquitous skills."""
    anchor = ROLES.get(title_key(title))
    if not anchor:
        return None
    profiles = {r.title: {canonical_skill(s) for s in r.skills} for group in GROUPS.values() for r in group}
    counts = Counter(s for profile in profiles.values() for s in profile)
    weights = {s: 1 + math.log((1 + len(profiles)) / (1 + n)) for s, n in counts.items()}
    base = profiles[anchor.title]
    results = []
    for name, other in profiles.items():
        shared = base & other
        if name == anchor.title or not shared:
            continue
        score = math.fsum(weights[s] for s in shared) / math.fsum(weights[s] for s in base | other)
        results.append({"title": name, "score": round(score, 5), "shared": sorted(shared),
                        "extra": sorted(other - base)})
    results.sort(key=lambda r: (-r["score"], r["title"]))
    return {"title": anchor.title, "skills": sorted(base), "roles": results[:5]}


def network(skills):
    """Each posting contributes at most once to a pair and each denominator."""
    singles = Counter()
    pairs = defaultdict(list)
    if len(skills) >= MIN_TEXT:
        for key, names in skills.items():
            singles.update(set(names))
            for pair in combinations(sorted(set(names)), 2):
                pairs[pair].append(key)
    ranked = sorted((p for p, ids in pairs.items() if len(ids) >= MIN_PAIR),
                    key=lambda p: (-len(pairs[p]), p))
    return [{"a": a, "b": b, "first": singles[a], "second": singles[b], "ids": pairs[a, b]}
            for a, b in ranked[:24]]


def deviation(value, history, floor):
    """Require an absolute effect as well as a robust deviation from prior observations."""
    if len(history) < 5:
        return False
    middle = median(history)
    mad = median(abs(v - middle) for v in history)
    return abs(value - middle) >= floor and abs(value - middle) > 3.5 * 1.4826 * mad


def _card(ad):
    return {"id": ad.posting_id, "title": ad.title, "employer": ad.employer,
            "url": safe_source_url(ad.url), "place": ad.location_display, "date": ad.posted_at}


def _words(value):
    return set(re.findall(r"[\w+#]+", normalized(value)))


def candidates(store, report):
    """Uncertain decisions for manual review. Never relax geography or date eligibility."""
    scope, run = report.scope, report.run_id
    role = ROLES.get(title_key(scope.role))
    variants = (role.title, *role.variants) if role else (scope.role,)
    targets = [_words(t) for t in variants]
    expected = {canonical_skill(skill) for skill in role.skills} if role else set()
    with store.connect() as db:
        rows = db.execute(
            "SELECT posting_json,disposition FROM postings WHERE run_id=? AND "
            "(disposition='accepted' OR (disposition='excluded' AND "
            "json_extract(analysis_json,'$.reason')='role_irrelevant')) ORDER BY posting_id", (run,),
        ).fetchall()
    ranked = []
    for raw, status in rows:
        ad = Posting.model_validate_json(raw)
        words = _words(ad.title)
        score = max((len(words & t) / max(1, len(words | t)) for t in targets), default=0)
        included = status == "accepted"
        if (included and score >= .6) or (not included and not score):
            continue
        skills = sorted(expected & {s.label for s in pre_extract_skills(ad.description)})
        if not included and score < .33 and not skills:
            continue
        ranked.append((abs(score - .5), ad.posting_id, ad, included, skills))
    for _, _, ad, included, skills in sorted(ranked)[:12]:
        reason = "Included with a different title" if included else "Excluded with overlapping title terms"
        yield "role", reason, [ad], skills


class Verdict(Contract):
    key: str = Field(pattern=r"^[a-f0-9]{64}$")
    choice: Literal["same", "distinct", "relevant", "unrelated", "clear"]


def review_items(store, report):
    run = report.run_id
    pairs = review_pairs(store.postings(run), store.pages(run))
    items = []
    seen = set()

    def append(kind, reason, ads, skills):
        key = fingerprint([VERSION, run, kind, reason, [a.model_dump() for a in ads]])
        if key not in seen:
            seen.add(key)
            items.append({"key": key, "kind": kind, "reason": reason, "ads": [_card(a) for a in ads],
                          "skills": skills, "choice": None})

    for reason, a, b in pairs:
        if reason in ("Possible repost", "Similar ads with conflicting pay"):
            append("pair", reason, [a, b], [])
            if len(items) == 12:
                break
    for item in candidates(store, report):
        append(*item)
    return items


def decisions(journal, owner, source, run, items, verdict=None):
    scope = (owner, source, run)
    with journal.connect() as db:
        if verdict:
            match = next((i for i in items if i["key"] == verdict.key), None)
            if not match:
                raise SharedError("run_not_found", 404)
            allowed = ("same", "distinct") if match["kind"] == "pair" else ("relevant", "unrelated")
            if verdict.choice == "clear":
                db.execute("DELETE FROM signal_reviews WHERE owner=? AND source=? AND run_id=? AND token=?",
                           (*scope, verdict.key))
            elif verdict.choice in allowed:
                db.execute("INSERT INTO signal_reviews VALUES(?,?,?,?,?) ON CONFLICT(owner,source,run_id,token) "
                           "DO UPDATE SET choice=excluded.choice", (*scope, verdict.key, verdict.choice))
            else:
                raise SharedError("invalid_review", 422)
        labels = dict(db.execute("SELECT token,choice FROM signal_reviews WHERE owner=? AND source=? AND run_id=?",
                                 scope))
    for item in items:
        item["choice"] = labels.get(item["key"])
    return items


def index_skills(skills):
    ids = defaultdict(list)
    for key, labels in skills.items():
        for label in labels:
            ids[label].append(key)
    return [{"name": label, "ids": ids[label]} for label in sorted(ids, key=lambda s: (-len(ids[s]), s))]


def signals(store, report):
    rows = store.accepted(report.run_id)
    notes = report.run_notes
    observed = next((f.posting_ids for f in report.insights if f.id == "observed_postings"), [])
    if (len(rows) != notes.accepted_ads or len({ad.source_id for ad, _ in rows}) != len(rows)
            or set(observed) != {ad.posting_id for ad, _ in rows}
            or any(not ad.source_id or ad.posting_id != ext.posting_id or not ext.relevant for ad, ext in rows)):
        raise ReportUnavailable("invalid_saved_brief")
    required, mentioned, cards = {}, {}, {}
    for ad, record in rows:
        if not ad.description.strip():
            continue
        key = ad.posting_id
        verified = ground(record, ad).skills
        required[key] = {s.label for s in verified if s.requirement == "required"}
        mentioned[key] = {s.label for s in verified}
        cards[key] = _card(ad)
    strict, broad = network(required), network(mentioned)
    counts = notes.counts
    checks = []
    if report.status != "complete":
        checks.append("Incomplete coverage. Interpret the visible postings as a partial sample.")
    for key, label in (("unreviewed", "postings not reviewed"), ("invalid_provider_rows", "invalid rows"),
                       ("flagged_pay_outliers", "pay outliers to inspect"),
                       ("pay_excluded_unverified_currency_or_period", "pay amounts with unclear currency or period"),
                       ("pay_excluded_conflicting_pay_sources", "conflicting pay amounts")):
        if n := counts.get(key):
            checks.append(f"{n} {label}.")
    return {"version": VERSION, "catalog": neighbors(report.scope.role), "snippets": len(cards),
            "required": strict, "mentions": broad, "cards": [cards[k] for k in cards if mentioned[k]],
            "requirements": index_skills(required), "vocabulary": index_skills(mentioned), "checks": checks}
