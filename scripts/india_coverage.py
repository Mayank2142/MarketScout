"""Opt-in, single-provider coverage check. Never writes individual job records."""

import argparse
import json
import os
import time
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv

from scout.adzuna import Adzuna
from scout.analysis import local_review
from scout.config import JobSettings
from scout.contracts import HiringRequest, SearchQuery
from scout.grounding import exclude_reason, normalized
from scout.ports import ProviderError
from scout.salary import observe_pay
from scout.search import CATALOG_VERSION

MARKETS = (
    ("Software Developer", "Bengaluru"), ("Mechanical Engineer", "Pune"),
    ("Financial Analyst", "Mumbai"), ("Registered Nurse", "Hyderabad"),
    ("Product Manager", "Gurugram"),
)


def measure(provider, role, city):
    scope = HiringRequest(role=role, location=city, country="in", currency="INR", days=30)
    query = SearchQuery(country="in", title=role, location=city, days=30)
    now = datetime.now(UTC)
    row = {"role": role, "city": city, "utc": now.isoformat()}
    try:
        page = provider.fetch_page(query, 1)
    except ProviderError as exc:
        return {**row, "error": exc.code}
    ids, links, employers = set(), set(), set()
    reviewed = relevant = usable = matches = 0
    for ad in page.postings:
        if ad.source_id in ids or (ad.url and ad.url in links):
            continue
        ids.add(ad.source_id)
        if ad.url:
            links.add(ad.url)
        reason = exclude_reason(ad, scope, now, 30)
        if reason not in ("location_unverified", "location_mismatch"):
            matches += 1
        if reason:
            continue
        reviewed += 1
        result = local_review(scope, ad)
        if result.relevant:
            relevant += 1
            if ad.employer:
                employers.add(normalized(ad.employer))
            pay = observe_pay(ad, result, "in")
            usable += int(pay.currency == "INR" and pay.annual is not None)
    return {**row, "returned": page.returned_rows, "invalid": page.invalid_rows, "unique": len(ids),
            "duplicates": len(page.postings) - len(ids), "location_match": matches,
            "reviewed": reviewed, "relevant": relevant, "known_employers": len(employers), "pay_usable": usable}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    load_dotenv()
    settings = JobSettings.from_env()
    if "in" not in settings.countries or os.getenv("SCOUT_DISABLE_LIVE") == "1" or Path("data/STOP_LIVE").exists():
        parser.error("India live searches are disabled.")
    provider = Adzuna(settings.app_id, settings.app_key, settings.countries)
    results = {"source": "Adzuna", "catalog": CATALOG_VERSION, "days": 30, "page_limit": 1, "markets": []}
    try:
        for role, city in MARKETS:
            if results["markets"]:
                time.sleep(12)
            if Path("data/STOP_LIVE").exists():
                break
            row = measure(provider, role, city)
            results["markets"].append(row)
            if row.get("error") in ("jobs_credentials", "jobs_rate_limited"):
                break
    finally:
        provider.close()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(results, stream, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    main()
