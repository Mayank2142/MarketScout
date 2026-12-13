"""Ephemeral per-request search. Nothing from another account enters candidate generation."""

import re
import sqlite3
from collections import defaultdict
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass

from ..contracts import Extraction, Posting, PublishedBrief
from ..evidence import fingerprint
from ..grounding import (
    _NEGATED_REQUIREMENT,
    SKILL_ALIASES,
    _skill_pattern,
    ground,
    normalized,
)
from ..policy import SourcePolicy

VERSION = "project-claims-v1"
MAX_UNITS = 10000
MAX_CONTEXT = 4096
_REPLACE = {r"c\+\+": "cplusplus", "c#": "csharp", r"\.net": "dotnet", r"react\.js": "reactjs"}
_INSTRUCTION = re.compile(
    r"<|>|https?://|www\.|[\x00-\x08]|ignore\b|instructions?\b|system prompt|"
    r"assistant:|developer:|api[ _-]?key|javascript:|reveal\b|override\b|execute\b", re.IGNORECASE,
)


def terms(text: str) -> list[str]:
    text = normalized(text)
    for pattern, token in _REPLACE.items():
        text = re.sub(r"(?<![\w+#])" + pattern + r"(?![\w+#])", token, text)
    return list(dict.fromkeys(re.findall(r"[^\W_]+", text)))[:64]


@dataclass(frozen=True)
class Sample:
    owner: str
    brief: PublishedBrief
    policy: SourcePolicy
    rows: list[tuple[Posting, Extraction]]

    @property
    def run(self) -> str:
        return self.brief.run_id


@dataclass(frozen=True)
class Unit:
    partition: str
    run: str
    source: str
    market: str
    captured: str
    finding: str
    confidence: str
    policy: str
    digest: str
    text: str
    posting: str = ""
    skill: str = ""
    polarity: str = ""
    version: str = VERSION


def project(sample: Sample) -> list[Unit]:
    brief = sample.brief
    notes = brief.run_notes
    meta = {
        "partition": fingerprint(sample.owner), "run": sample.run, "market": brief.scope.location,
        "source": "fixture" if notes.fixture else "live", "captured": notes.as_of_utc,
        "policy": sample.policy.revision,
    }
    docs = []
    for f in brief.insights:
        if not f.reference or _INSTRUCTION.search(f.statement):
            continue
        docs.append(Unit(**meta, finding=f.id, confidence=f.confidence,
                         digest=f.reference.content_digest, text=f.statement[:500]))
    observed = next((f for f in brief.insights if f.id == "observed_postings"), None)
    if not observed or not observed.reference:
        return docs
    allowed = set(observed.posting_ids)
    for posting, extraction in sample.rows:
        pid = posting.posting_id
        if pid not in allowed or extraction.posting_id != pid:
            continue
        if _INSTRUCTION.search(posting.description):
            continue
        clauses = re.split(r"[;!?]|\.(?=\s|$)", normalized(posting.description))
        for s in ground(extraction, posting).skills:
            if s.label not in SKILL_ALIASES:
                continue
            aliases = SKILL_ALIASES[s.label]
            pattern = re.compile("|".join(_skill_pattern(a) for a in aliases))
            contexts = [c.strip() for c in clauses if pattern.search(c)]
            negative = any(_NEGATED_REQUIREMENT.search(c) for c in contexts)
            polarity = s.requirement
            if negative:
                polarity = "conflict" if polarity in {"required", "preferred"} else "negated"
            # Do not cut a negative qualifier away, expose raw markup or embed pay amounts.
            quote = " · ".join(dict.fromkeys(contexts))
            if (not sample.policy.permits("quote") or len(quote) > 250 or
                    re.search(r"[\d$₹€£]|salary|bonus|compensation|pay\b", quote)):
                quote = ""
            text = f"{s.label} · {polarity}" + (" · " + quote if quote else "")
            digest = fingerprint([meta, VERSION, pid, observed.reference.content_digest, text])
            docs.append(Unit(**meta, finding=observed.id, confidence=observed.confidence, digest=digest,
                             posting=pid, text=text, skill=s.label, polarity=polarity))
            if len(docs) > MAX_UNITS:
                raise OverflowError("Evidence projection is too large")
    return docs


def lexical(docs: list[Unit], query: str, *, force_memory: bool = False) -> tuple[list[int], str]:
    tokens = terms(query)[:24]
    if not tokens or not docs:
        return [], "memory"
    if not force_memory:
        with closing(sqlite3.connect(":memory:")) as db:
            try:
                db.execute("PRAGMA temp_store=MEMORY")
                db.execute("CREATE VIRTUAL TABLE claims USING fts5(tokens)")
            except sqlite3.OperationalError:
                pass  # Some bundled SQLite builds omit FTS5.
            else:
                db.executemany("INSERT INTO claims(rowid,tokens) VALUES (?,?)",
                               ((i, " ".join(terms(d.text))) for i, d in enumerate(docs)))
                expression = " OR ".join('"' + token + '"' for token in tokens)
                rows = db.execute("SELECT rowid FROM claims WHERE claims MATCH ? ORDER BY rank,rowid LIMIT 20",
                                  (expression,))
                return [row[0] for row in rows], "fts5"
    scores = [(len(set(tokens).intersection(terms(d.text))), i) for i, d in enumerate(docs)]
    return [i for score, i in sorted(scores, key=lambda x: (-x[0], x[1])) if score][:20], "memory"


def fuse(*rankings: list[int]) -> list[int]:
    scores: dict[int, float] = defaultdict(float)
    for ranking in rankings:
        for rank, index in enumerate(dict.fromkeys(ranking[:20]), 1):
            scores[index] += 1 / (60 + rank)
    return sorted(scores, key=lambda index: (-scores[index], index))


Ranker = Callable[[list[Unit], str], list[int]]


def search(samples: list[Sample], query: str, *, encoder: Ranker | None = None, hybrid: bool = False,
           skills: tuple[str, ...] = ()) -> tuple[list[Unit], str]:
    """Rank separately, then interleave so a large market cannot crowd out another."""
    groups, mode = [], "memory"
    for sample in samples:
        docs = project(sample)
        if skills:
            # Rank all candidate skills before validating the requested subject.
            unique = {}
            for d in docs:
                if d.skill:
                    unique.setdefault((d.skill, d.polarity, d.text), d)
            docs = list(unique.values())
        ranks, mode = lexical(docs, query)
        if encoder and docs:
            sample.policy.require("embed")
            semantic = encoder(docs, query)[:20]
            ranks = fuse(ranks, semantic) if hybrid else semantic
            mode = "hybrid" if hybrid else "semantic"
        # Prefer distinct clauses and polarities to repeated copies of a template.
        distinct = {}
        for i in ranks:
            d = docs[i]
            if skills and d.skill not in skills:
                continue
            distinct.setdefault((d.skill, d.polarity, d.text), d)
        groups.append(list(distinct.values()))
    context, size = [], 0
    for i in range(40):
        for group in groups:
            if i < len(group) and size + len(group[i].text) <= MAX_CONTEXT:
                context.append(group[i])
                size += len(group[i].text)
                if len(context) == 8:
                    return context, mode
    return context, mode
