"""Explicit pytest entry points. No expensive timing loops in normal test discovery."""
import json
import os
import sys
from pathlib import Path


def _prepare(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    monkeypatch.setattr(sys, "argv", ["benchmark", *json.loads(os.environ["SCOUT_BENCH_ARGS"])])


def test_market_evaluation(monkeypatch):
    _prepare(monkeypatch)
    from evaluate_markets import main
    main()


def test_batch_review(monkeypatch):
    _prepare(monkeypatch)
    from benchmark_batch_review import main
    main()


def test_review_agreement(monkeypatch):
    _prepare(monkeypatch)
    from score_review import main
    main()
