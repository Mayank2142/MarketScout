"""Capture or summarize bounded personal market research from the normal search workflow."""

import argparse
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .compare import compare_briefs
from .config import Limits, ModelSettings, live_disabled
from .contracts import MarketBrief
from .evidence import EvidenceStore
from .grounding import normalized, parse_date
from .policy import ADZUNA, model_transfer_allowed
from .render import publish_brief, write_export
from .runtime import open_runtime
from .salary import pay_benchmark
from .service import ServiceError
from .shared import single_web_worker

SCOPES = (
    ("Data Analyst", "Austin, Texas"),
    ("Data Analyst", "Chicago, Illinois"),
    ("Registered Nurse", "Chicago, Illinois"),
)
WAVES = ("baseline", "week-2", "week-3")
LIMITS = Limits(target=50, accepted=120, pages=6, pages_per_variant=2, page_size=25,
                jobs_calls=8, model_calls=14, batch_size=25)
PROTOCOL = "personal-us-markets-v1"


def run_key(wave: str, request: str) -> str:
    return str(uuid5(NAMESPACE_URL, f"MarketScout/{PROTOCOL}/{wave}/{request}"))


def _scope_matches(brief: MarketBrief, role: str, market: str) -> bool:
    scope = brief.scope
    return (scope.country == "us" and normalized(scope.role) == normalized(role)
            and normalized(scope.location) == normalized(market)
            and not scope.seniority and not scope.work_mode and scope.days in (None, 30)
            and scope.currency in (None, "USD"))


def _rate(numerator: int, denominator: int) -> dict:
    return {"qualified": numerator, "total": denominator, "rate": numerator / denominator if denominator else None}


def _results(directory: Path) -> dict:
    store = EvidenceStore(directory / "evidence.db")
    waves = []
    tallies = Counter()
    for wave in WAVES:
        marker = directory / f"{wave}.json"
        if not marker.exists():
            continue
        receipt = json.loads(marker.read_text(encoding="utf-8"))
        cases, candidates = [], []
        for status in receipt["cases"]:
            role, market = status["role"], status["market"]
            run_id = run_key(wave, f"{role}, {market}")
            brief = store.brief(run_id)
            case = {**status, "pay": None, "stop_reason": None}
            if brief and not brief.run_notes.fixture and _scope_matches(brief, role, market):
                brief = publish_brief(brief, manifest=store.manifest(run_id))
                pay = pay_benchmark(brief)
                case.update(
                    pay=pay.model_dump(mode="json"), stop_reason=brief.run_notes.search_stop_reason,
                    reviewed=brief.run_notes.analysed_ads,
                )
                tallies[pay.status] += 1
                candidates.append((role, market, brief))
            elif brief:
                case["status"] = "scope_mismatch"
            elif status["status"] in {"complete", "partial"}:
                case["status"] = "missing_saved_brief"
            tallies["runs"] += 1
            cases.append(case)
        comparisons = []
        for (role_a, market_a), (role_b, market_b) in combinations(SCOPES, 2):
            if role_a != role_b:
                continue
            a = next((brief for role, market, brief in candidates if (role, market) == (role_a, market_a)), None)
            b = next((brief for role, market, brief in candidates if (role, market) == (role_b, market_b)), None)
            result = compare_briefs(a, b) if a and b else None
            median = result is not None and result.median_difference is not None
            disclosure = result is not None and result.disclosure_difference is not None
            comparisons.append({
                "role": role_a, "markets": [market_a, market_b], "median_qualified": median,
                "disclosure_qualified": disclosure,
                "blockers": result.blockers if result else ["Missing or mismatched study brief"],
                "pay_blockers": result.pay_blockers if result else [],
                "disclosure_blockers": result.disclosure_blockers if result else [],
            })
            tallies.update({"pairs": 1, "median": int(median), "disclosure": int(disclosure),
                            "either": int(median or disclosure)})
        waves.append({"wave": wave, "captured_utc": receipt["captured_utc"], "model": receipt["model"],
                      "cases": cases, "comparisons": comparisons})
    return {
        "protocol": PROTOCOL, "source": {"label": "The Adzuna API", "url": "https://www.adzuna.com/"},
        "total_planned_waves": len(WAVES), "bounds_per_run": {"jobs": LIMITS.jobs_calls, "model": LIMITS.model_calls},
        "rates": {
            "any_pay_estimate": _rate(tallies["supported"] + tallies["directional"], tallies["runs"]),
            "supported_pay_estimate": _rate(tallies["supported"], tallies["runs"]),
            "median_comparison": _rate(tallies["median"], tallies["pairs"]),
            "disclosure_comparison": _rate(tallies["disclosure"], tallies["pairs"]),
            "any_numeric_comparison": _rate(tallies["either"], tallies["pairs"]),
        },
        "waves": waves,
    }


def _capture(directory: Path, wave: str) -> None:
    marker = directory / f"{wave}.json"
    if marker.is_file():
        return
    with single_web_worker(directory):
        if marker.is_file():
            return
        now = datetime.now(UTC)
        previous = WAVES[WAVES.index(wave) - 1] if wave != "baseline" else None
        if live_disabled(directory):
            raise ValueError("Live collection is disabled.")
        model = ModelSettings.from_env().model if model_transfer_allowed(ADZUNA) else "local-title-v1"
        if previous:
            prior = directory / f"{previous}.json"
            if not prior.is_file():
                raise ValueError(f"Capture the {previous} wave first.")
            last = json.loads(prior.read_text(encoding="utf-8"))
            last_time = parse_date(last["captured_utc"])
            if last_time is None or now.date() < last_time.date() + timedelta(days=7):
                raise ValueError("Keep at least seven days between live waves.")
            if last["model"] != model:
                raise ValueError(f"This study uses the configured {last['model']} model from the previous wave.")
        with open_runtime(directory, live=True, search=True, limits=LIMITS) as service:
            outcomes = []
            for role, market in SCOPES:
                request = f"{role}, {market}"
                run_id = run_key(wave, request)
                existing = service.store.has_run(run_id)
                try:
                    run = service.start(request, run_id=run_id)
                    if existing and run.status in {"running", "ready_to_search", "ready_for_analysis"}:
                        run = service.recover(run_id)
                    if run.status == "waiting_input" and run.clarification_round == 0 and run.interrupt_id:
                        clarification = (
                            f"Keep the exact role {role} and the city limits of {market}, USA. "
                            "Include any seniority and work arrangement. Use USD and the default 30-day window."
                        )
                        run = service.resume(run_id, run.interrupt_id, {
                            question.id: clarification for question in run.pending_questions
                        })
                    outcomes.append({"role": role, "market": market, "status": run.status,
                                     "error": run.error_code, "usage": service.store.usage(run_id)})
                except ServiceError as error:
                    outcomes.append({"role": role, "market": market, "status": "failed", "error": str(error)})
        write_export(marker, json.dumps({"captured_utc": now.isoformat(), "model": model, "cases": outcomes}, indent=2) + "\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/market-study-v1"))
    parser.add_argument("--output", type=Path, help="Defaults to results.json inside the private data directory.")
    parser.add_argument("--capture", choices=WAVES, help="Opt in to live provider calls for one weekly wave.")
    args = parser.parse_args(argv)
    try:
        if args.capture:
            _capture(args.data_dir, args.capture)
        report = _results(args.data_dir)
    except (OSError, ValueError) as error:
        parser.exit(2, f"Study could not run. {error}\n")
    write_export(args.output or args.data_dir / "results.json", json.dumps(report, indent=2) + "\n")
    print(json.dumps({"completed_waves": len(report["waves"]), "rates": report["rates"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
