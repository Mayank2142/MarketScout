"""Offline comparison on approved, adjudicated numeric features. No app or provider access."""

import argparse
import hashlib
import json
from collections import Counter
from datetime import UTC, date, datetime
from math import exp
from pathlib import Path
from time import perf_counter
from typing import Annotated, Literal

from pydantic import Field, StrictBool

from .contracts import Contract

Unit = Annotated[float, Field(ge=0, le=1, strict=True)]
Token = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]


class Example(Contract):
    key: Token
    employer: Token
    city: Token
    cluster: Token
    language: Token
    sector: Token
    day: date
    split: Literal["train", "holdout"]
    # Label adjudicated independently of both the heuristic and the new model.
    label: StrictBool
    baseline: StrictBool
    title_overlap: Unit
    text_overlap: Unit
    skill_overlap: Unit


class Study(Contract):
    task: Literal["duplicate", "relevance"]
    source: Literal["Adzuna"]
    authorization: Token
    reviewer: Token
    expires: date
    adjudicated: StrictBool
    examples: list[Example] = Field(min_length=1, max_length=10000)


def _split(study):
    if not study.adjudicated or study.expires <= datetime.now(UTC).date():
        raise ValueError("Valid authorization and adjudicated labels required.")
    if len({r.key for r in study.examples}) != len(study.examples):
        raise ValueError("Repeated observation.")
    train = [r for r in study.examples if r.split == "train"]
    test = [r for r in study.examples if r.split == "holdout"]
    for part, floor in [(train, 30), (test, 15)]:
        counts = Counter(r.label for r in part)
        if min(counts[True], counts[False]) < floor:
            raise ValueError("Need 30 examples per class in training and 15 per class in holdout.")
    if max(r.day for r in train) >= min(r.day for r in test):
        raise ValueError("Holdout must be strictly later than training.")
    for field in ("employer", "cluster", "city"):
        if {getattr(r, field) for r in train} & {getattr(r, field) for r in test}:
            raise ValueError(f"Overlapping {field} groups.")
    return train, test


def _features(row):
    return 1., row.title_overlap, row.text_overlap, row.skill_overlap


def _probability(features, weights):
    return 1 / (1 + exp(-sum(a * b for a, b in zip(features, weights, strict=True))))


def _fit(train):
    # Fixed L2-regularized logistic baseline. Holdout data never chooses weights or thresholds.
    rows = [(_features(row), int(row.label)) for row in train]
    weights = [0.] * 4
    for _ in range(160):
        grad = [0.] * 4
        for features, label in rows:
            delta = _probability(features, weights) - label
            for i, value in enumerate(features):
                grad[i] += delta * value
        for i in range(4):
            weights[i] -= grad[i] / len(rows) + (.001 * weights[i] if i else 0)
    return weights


def _metrics(pairs):
    n = len(pairs)
    tp = sum(p >= .5 and y for p, y in pairs)
    fp = sum(p >= .5 and not y for p, y in pairs)
    fn = sum(p < .5 and y for p, y in pairs)
    return {
        "n": n, "false_positives": fp, "false_negatives": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "brier": sum((p - y) ** 2 for p, y in pairs) / n,
        "uncertain": sum(.25 < p < .75 for p, _ in pairs),
    }


def evaluate(study):
    train, test = _split(study)
    start = perf_counter()
    weights = _fit(train)
    fitted = perf_counter()
    scores = [_probability(_features(row), weights) for row in test]
    elapsed = perf_counter() - fitted

    def compare(indices):
        return {
            "current": _metrics([(float(test[i].baseline), test[i].label) for i in indices]),
            "shadow": _metrics([(scores[i], test[i].label) for i in indices]),
        }

    slices = {}
    for field in ("sector", "language"):
        groups = {}
        for i, row in enumerate(test):
            groups.setdefault(getattr(row, field), []).append(i)
        slices[field] = {key: compare(ids) for key, ids in groups.items() if len(ids) >= 10}
    return {
        "method": "logistic-v1", "task": study.task, "mode": "offline-only", "threshold": .5,
        "training_size": len(train), "overall": compare(range(len(test))), "slices": slices,
        "fit_ms": round(1000 * (fitted - start), 3), "holdout_ms": round(1000 * elapsed, 3),
        "provider_calls": 0, "expires": study.expires.isoformat(),
        "training_end": max(r.day for r in train).isoformat(),
        "holdout_start": min(r.day for r in test).isoformat(),
        "decision": "Keep the existing workflow. Independent approval required for any deployment.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("--authorized", required=True, action="store_true",
                        help="Confirm permission for this offline study.")
    args = parser.parse_args()
    if not args.study.is_file() or args.study.stat().st_size > 5_000_000:
        parser.error("Supply a local study file up to 5 MB.")
    raw = args.study.read_bytes()
    try:
        study = Study.model_validate_json(raw, strict=True)
    except ValueError:
        parser.error("Invalid study. Supply only the approved feature schema.")
    try:
        output = evaluate(study)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps({**output, "study_sha256": hashlib.sha256(raw).hexdigest()}, indent=2))


if __name__ == "__main__":
    main()
