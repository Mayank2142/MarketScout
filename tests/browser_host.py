"""Serve the browser assertions within a temporary, credential-free offline pytest case."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from scout.api import create_app


def test_browser_session(monkeypatch):
    monkeypatch.setenv("SCOUT_DISABLE_LIVE", "1")
    Path("tmp").mkdir(exist_ok=True)
    with TemporaryDirectory(dir="tmp", prefix="browser-pytest-") as tmp:
        uvicorn.run(create_app(Path(tmp)), host="127.0.0.1", port=int(os.environ["SCOUT_TEST_PORT"]),
                    proxy_headers=False)
