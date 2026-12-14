"""Offline tests are the only workspace permitted to open synthetic providers."""
import pytest

from scout import policy


@pytest.fixture(autouse=True)
def offline_evidence(request, monkeypatch):
    if request.node.get_closest_marker("live") is None:
        monkeypatch.setattr(policy, "OFFLINE_TESTS", True)
        monkeypatch.setenv("PYTHON_DOTENV_DISABLED", "1")
        for key in ("OPENAI_API_KEY", "OPENAI_MODEL", "SCOUT_OPENAI_FREE_KEY_SHA256",
                    "SCOUT_OPENAI_FREE_UNTIL", "SCOUT_ADZUNA_OPENAI_TRANSFER", "ADZUNA_APP_KEY", "ADZUNA_APP_ID", "GEMINI_API_KEY", "SCOUT_ADZUNA_MODEL_TRANSFER",
                    "SCOUT_ASSESSMENT_MODE", "SCOUT_WEB_ORIGIN", "SCOUT_FIREBASE_PROJECT",
                    "SCOUT_GOOGLE_MEMBERS"):
            monkeypatch.delenv(key, raising=False)
