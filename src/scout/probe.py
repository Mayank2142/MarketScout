"""Opt-in Phase 1 capability probe. Print only redacted results."""

import argparse
import json

from .adzuna import Adzuna
from .config import Settings
from .contracts import SearchQuery, ToolProposal
from .models import ChatModels, ModelError
from .ports import ProviderError


def inspect_capabilities(provider, model, query: SearchQuery) -> dict:
    try:
        selected = model.select({"approved_queries": [query.model_dump(mode="json")]})
        if not isinstance(selected.payload, list) or len(selected.payload) != 1:
            raise ValueError
        proposal = ToolProposal.model_validate(selected.payload[0])
        if proposal.name != "search_jobs" or SearchQuery.model_validate(proposal.arguments) != query:
            raise ValueError
        tool = {"status": "ok"}
    except (ModelError, ValueError):
        tool = {"status": "failed", "code": "invalid_or_unavailable_tool_selection"}

    try:
        page = provider.fetch_page(query, 1)
        jobs = {
            "status": "ok",
            "country_tested": query.country,
            "rows": page.returned_rows,
            "valid_rows": len(page.postings),
            "invalid_rows": page.invalid_rows,
            "coverage": {
                "dated": sum(bool(p.posted_at) for p in page.postings),
                "located": sum(bool(p.locations) for p in page.postings),
                "employer": sum(bool(p.employer) for p in page.postings),
                "snippet": sum(bool(p.description) for p in page.postings),
                "pay_amount": sum(
                    p.salary_min is not None or p.salary_max is not None for p in page.postings
                ),
                "pay_period": sum(p.salary_period is not None for p in page.postings),
                "prediction_flag": sum(p.salary_predicted is not None for p in page.postings),
            },
            "account_quota_verified": False,
        }
    except ProviderError as error:
        jobs = {"status": "failed", "code": error.code, "country_tested": query.country}

    return {"model_tool_binding": tool, "jobs_api": jobs}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="Use real provider requests.")
    parser.add_argument("--country", default="us")
    parser.add_argument("--title", default="Data Analyst")
    parser.add_argument("--location", default="Austin, Texas")
    args = parser.parse_args()
    if not args.live:
        parser.error("--live is required to send a real probe")
    try:
        settings = Settings.from_env()
    except ValueError as error:
        print(json.dumps({"status": "configuration_required", "detail": str(error)}))
        return 2
    query = SearchQuery(
        country=args.country.strip().lower(), title=args.title, location=args.location, days=30
    )
    if query.country not in settings.countries:
        print(json.dumps({"status": "failed", "code": "unsupported_country"}))
        return 2
    provider = Adzuna(settings.app_id, settings.app_key, settings.countries, page_size=5)
    try:
        try:
            model = ChatModels(settings)
        except (ValueError, TypeError):
            print(json.dumps({"status": "failed", "code": "model_configuration_invalid"}))
            return 2
        report = inspect_capabilities(provider, model, query)
    finally:
        provider.close()

    print(json.dumps(report, indent=2))
    return 0 if all(check["status"] == "ok" for check in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
