"""Adzuna-only review hints. Distinct IDs never collapse on title similarity."""

import re
from collections import defaultdict
from itertools import combinations

from .adzuna import safe_source_url
from .contracts import Posting
from .grounding import normalized, parse_date
from .salary import explicit_pay


def _pay(ad):
    claim = explicit_pay(ad.description, ad.source_id.partition(":")[0])
    return (ad.salary_min, ad.salary_max, ad.salary_currency, ad.salary_period, ad.salary_predicted,
            claim[0] if claim else None)


def _summary(ad):
    return {"id": ad.posting_id, "title": ad.title, "employer": ad.employer,
            "location": ad.location_display, "posted": ad.posted_at, "snippet": ad.description,
            "url": safe_source_url(ad.url), "low": ad.salary_min, "high": ad.salary_max,
            "currency": ad.salary_currency, "period": ad.salary_period, "predicted": ad.salary_predicted}


def review_pairs(rows, pages):
    accepted = {ad.posting_id: ad for ad, state in rows if state == "accepted"}
    links = {link: ad for ad in accepted.values() if (link := safe_source_url(ad.url))}
    for page in pages:
        for raw in page.get("pay_revisions", []):
            updated = Posting.model_validate(raw)
            if original := accepted.get(updated.posting_id):
                yield "ID with changed pay", original, updated
    for ad, state in rows:
        if (state == "duplicate" and (original := links.get(safe_source_url(ad.url)))
                and _pay(ad) != _pay(original)):
            yield "Shared URL with conflicting pay", original, ad
    groups = defaultdict(list)
    for ad in accepted.values():
        date = parse_date(ad.posted_at)
        loc = ad.location_display or ", ".join(ad.locations)
        if not date or not ad.employer or not loc:
            continue
        key = (normalized(ad.employer), normalized(ad.title), normalized(loc), date.date())
        tokens = set(re.findall(r"\w+", normalized(ad.description)))
        if len(tokens) >= 12:
            groups[key].append((ad, tokens))
    for group in groups.values():
        for (left, a), (right, b) in combinations(group, 2):
            if len(a & b) / len(a | b) >= .90:
                reason = "Possible repost" if _pay(left) == _pay(right) else "Similar ads with conflicting pay"
                yield reason, left, right


def review_page(store, run, offset):
    pairs = list(review_pairs(store.postings(run), store.pages(run)))
    return {"total": len(pairs), "items": [
        {"reason": reason, "first": _summary(a), "second": _summary(b)}
        for reason, a, b in pairs[offset:offset+10]
    ]}
