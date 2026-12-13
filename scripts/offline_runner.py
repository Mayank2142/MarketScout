"""Keep synthetic CLI benchmarks under the same offline-only policy as CI."""
import subprocess
import sys
from pathlib import Path


def run(case: str) -> None:
    import json
    import os

    root = Path(__file__).resolve().parents[1]
    environment = dict(os.environ, PYTHON_DOTENV_DISABLED="1", SCOUT_BENCH_ARGS=json.dumps(sys.argv[1:]))
    for key in ("ADZUNA_APP_KEY", "ADZUNA_APP_ID", "GEMINI_API_KEY", "SCOUT_ADZUNA_MODEL_TRANSFER"):
        environment.pop(key, None)
    target = root / "tests" / "offline_benchmarks.py"
    raise SystemExit(subprocess.call(
        [sys.executable, "-m", "pytest", "-q", "-s", f"{target}::test_{case}"], env=environment,
    ))
