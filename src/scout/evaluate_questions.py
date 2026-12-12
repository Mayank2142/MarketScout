"""Score evidence selections on published regressions or a frozen synthetic holdout."""

import argparse
import json
from dataclasses import dataclass
from pathlib import Path

from .brief_questions import BriefAssistant, QuestionAnswer
from .contracts import Contract, MarketBrief


@dataclass(frozen=True)
class Case:
    name: str
    sample: str
    question: str
    required: tuple[str, ...] = ()
    optional: tuple[str, ...] = ()
    use_model: bool = True
    category: str | None = None


class Holdout(Contract):
    version: int
    briefs: dict[str, MarketBrief]
    cases: list[Case]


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


def score_case(case: Case, answer: QuestionAnswer, *, live: bool) -> str:
    expected_mode = "ai" if live and case.use_model else "saved"
    if (answer.mode != expected_mode and answer.guard is None) or answer.fallback is not None:
        return "unavailable"
    ids = set(answer.finding_ids)
    if set(case.required) <= ids <= set(case.required + case.optional):
        return "pass"
    return "incorrect_refusal" if not ids else "incorrect_answer"


def _evaluate(cases: list[Case] | tuple[Case, ...], reports: dict[str, MarketBrief], *, live: bool) -> dict:
    assistant = BriefAssistant()
    model_calls = 0

    def count_call() -> bool:
        nonlocal model_calls
        model_calls += 1
        return True

    results = []
    for case in cases:
        answer = assistant.answer(
            reports[case.sample], case.question, use_ai=live, reserve_model_call=count_call,
        )
        outcome = score_case(case, answer, live=live)
        results.append({
            "case": case.name, "category": case.category, "passed": outcome == "pass", "outcome": outcome,
            "expected": "answer" if case.required else "refuse", "required_ids": case.required,
            "finding_ids": answer.finding_ids, "mode": answer.mode, "fallback": answer.fallback,
            "guard": answer.guard,
        })
    return {
        "passed": sum(row["passed"] for row in results), "total": len(results), "model_calls": model_calls,
        "correct_answers": sum(row["passed"] and row["expected"] == "answer" for row in results),
        "correct_refusals": sum(row["passed"] and row["expected"] == "refuse" for row in results),
        "incorrect_answers": sum(row["outcome"] == "incorrect_answer" for row in results),
        "incorrect_refusals": sum(row["outcome"] == "incorrect_refusal" for row in results),
        "unavailable": sum(row["outcome"] == "unavailable" for row in results),
        "cases": results,
    }


def evaluate(samples: Path, *, live: bool = False) -> dict:
    cases = LIVE_CASES if live else LOCAL_CASES
    reports = {
        name: MarketBrief.model_validate_json((samples / name / "brief.json").read_bytes())
        for name in {item.sample for item in cases}
    }
    return _evaluate(cases, reports, live=live)


def evaluate_holdout(path: Path, *, live: bool = False) -> dict:
    suite = Holdout.model_validate_json(path.read_bytes())
    if not all(brief.run_notes.fixture for brief in suite.briefs.values()):
        raise ValueError("Holdout briefs must be synthetic fixture data.")
    if live:
        # The production UI keeps fixture runs offline. Only this benchmark opts in.
        for brief in suite.briefs.values():
            brief.run_notes.fixture = False
    return {
        "suite": "synthetic holdout", "version": suite.version,
        **_evaluate(suite.cases, suite.briefs, live=live),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--samples", type=Path, default=Path("samples"))
    parser.add_argument("--suite", choices=("regression", "holdout"), default="regression")
    parser.add_argument("--holdout", type=Path, default=Path("benchmarks/brief-questions.json"))
    parser.add_argument("--live", action="store_true", help="Run up to ten OpenAI calls on public or synthetic briefs.")
    args = parser.parse_args(argv)
    report = evaluate_holdout(args.holdout, live=args.live) if args.suite == "holdout" else evaluate(args.samples, live=args.live)
    print(json.dumps(report, indent=2))
    return int(report["passed"] != report["total"])


if __name__ == "__main__":
    raise SystemExit(main())
