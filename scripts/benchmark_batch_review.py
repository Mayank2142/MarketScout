"""Compare one and two LangGraph review workers on the same synthetic postings."""

import argparse
import json
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from scout.config import Limits
from scout.evidence import fingerprint
from scout.fixtures import FixtureJobs, fixture_review
from scout.graph import fixture_intake
from scout.search import SearchAdapters, fixture_select
from scout.service import RunService

REQUEST = "Data Analyst, Denver, Colorado"
LIMITS = Limits(target=20, batch_size=5)


def _measure(directory: Path, workers: int, delay: float) -> tuple[float, int, str]:
    jobs = FixtureJobs()

    def adapter(payload):
        sleep(delay)
        return fixture_review(payload)

    with RunService(
        directory, fixture_intake, countries=jobs.countries, model_version="latency-fixture",
        limits=LIMITS, search_adapters=SearchAdapters(fixture_select, jobs),
        analysis_adapter=adapter, review_workers=workers,
    ) as service:
        started = perf_counter()
        run = service.start(REQUEST)
        duration_ms = (perf_counter() - started) * 1000
        brief = service.brief(run.run_id)
        assert brief.run_notes.accepted_ads == LIMITS.target
        evidence = fingerprint([finding.model_dump(mode="json") for finding in brief.insights])
        return duration_ms, len(service.store.calls(run.run_id, "model:review")), evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=10, help="Paired measurements per worker count.")
    parser.add_argument("--delay-ms", type=int, default=150, help="Simulated model latency per review call.")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.runs < 2 or args.delay_ms < 0:
        parser.error("Use at least two runs and a nonnegative delay.")

    measurements = {1: [], 2: []}
    with TemporaryDirectory(prefix="scout-batch-benchmark-") as directory:
        for run in range(args.runs):
            for workers in ((1, 2) if run % 2 == 0 else (2, 1)):
                sample = _measure(Path(directory) / f"{run}-{workers}", workers, args.delay_ms / 1000)
                measurements[workers].append(sample)
    assert len({evidence for samples in measurements.values() for _, _, evidence in samples}) == 1
    result = {
        "mode": "synthetic offline fixture",
        "request": REQUEST,
        "runs_per_configuration": args.runs,
        "simulated_delay_per_review_call_ms": args.delay_ms,
        "matching_findings_and_evidence": True,
        "workers": {},
    }
    for workers, samples in measurements.items():
        durations = [elapsed for elapsed, _, _ in samples]
        result["workers"][workers] = {
            "median_ms": round(median(durations), 1),
            "p95_ms": round(quantiles(durations, n=20, method="inclusive")[-1], 1),
            "review_calls_per_run": sorted({calls for _, calls, _ in samples}),
            "paid_provider_calls": 0,
        }
    data = json.dumps(result, indent=2) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as stream:
            stream.write(data)
    print(data, end="")


if __name__ == "__main__":
    from offline_runner import run
    run("batch_review")
