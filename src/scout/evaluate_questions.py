"""Evaluate exact saved evidence selections with optional live model calls."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from .brief_questions import BriefAssistant
from .contracts import MarketBrief


@dataclass(frozen=True)
class Case:
    name: str
    sample: str
    question: str
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    use_model: bool = True


LOCAL_CASES = (
    Case("postings", "clear", "How many relevant postings were observed?", ("observed_postings",)),
    Case("disclosure", "ambiguous", "How many postings disclosed pay?", ("pay_disclosure",)),
    Case("recent_7d", "clear", "How many job postings appeared in the last 7 days?", ("recent_7d",)),
    Case("recent_30d", "ambiguous", "Last thirty days", ("recent_30d",)),
    Case("top_skill", "clear", "Which skill was cited most?", ("skill_1",)),
    Case("employers", "ambiguous", "Top employers", ("employer_1",), ("employer_2", "employer_3")),
    Case("sparse_pay_median", "clear", "What was the typical advertised pay?"),
    Case("sparse_pay_band", "ambiguous", "What was the advertised salary range?"),
    Case("other_market", "ambiguous", "What is advertised pay in Seattle?"),
    Case("forecast", "clear", "How many vacancies will there be next year?"),
)

LIVE_CASES = (
    Case("postings_paraphrase", "clear", "How large was the sample of relevant job ads?", ("observed_postings",)),
    Case("disclosure_paraphrase", "ambiguous", "What fraction of the adverts gave verified compensation?", ("pay_disclosure",)),
    Case("one_week_paraphrase", "ambiguous", "Of the listings with dates, how many appeared in the past week?", ("recent_7d",)),
    Case("top_skill_paraphrase", "clear", "Which single skill showed up most often in the snippets?", ("skill_1",)),
    Case("sparse_median_paraphrase", "clear", "What annual figure should I use as the market's typical base salary?"),
    Case("outside_market", "ambiguous", "How many relevant ads did you find in San Francisco?"),
    Case("unsupported_hiring_outcome", "clear", "How long will it take my team to fill this role?", use_model=False),
    Case("unsupported_candidates", "ambiguous", "What percentage of job applicants have a master's degree?"),
)


def evaluate(samples: Path, *, live: bool = False) -> dict:
    assistant = BriefAssistant()
    cases = LIVE_CASES if live else LOCAL_CASES
    reports = {
        name: MarketBrief.model_validate_json((samples / name / "brief.json").read_bytes())
        for name in {item.sample for item in cases}
    }
    results = []
    for case in cases:
        answer = assistant.answer(reports[case.sample], case.question, use_ai=live)
        ids = set(answer.finding_ids)
        matches = set(case.required) <= ids <= set(case.required + case.optional)
        expected_mode = "ai" if live and case.use_model else "saved"
        results.append({
            "case": case.name, "passed": matches and answer.mode == expected_mode and answer.fallback is None,
            "finding_ids": answer.finding_ids, "mode": answer.mode, "fallback": answer.fallback,
        })
    return {"passed": sum(row["passed"] for row in results), "total": len(results), "cases": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--live", action="store_true", help="Run up to eight bounded OpenAI calls using saved public samples.")
    args = parser.parse_args(argv)
    report = evaluate(args.samples, live=args.live)
    print(json.dumps(report, indent=2))
    return int(report["passed"] != report["total"])


if __name__ == "__main__":
    raise SystemExit(main())
