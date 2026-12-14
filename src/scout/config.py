import hashlib
import hmac
import os
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv

ModelProvider = Literal["gemini", "openai"]
OPENAI_ADAPTER = "openai-chat-completions-v1"


def openai_authorized(key: str) -> bool:
    """Local operator attestation, never a substitute for a non-billable upstream account."""
    try:
        until = datetime.fromisoformat(os.getenv("SCOUT_OPENAI_FREE_UNTIL", ""))
        digest = os.getenv("SCOUT_OPENAI_FREE_KEY_SHA256", "")
        return bool(key and until.tzinfo and datetime.now(UTC) < until
                    and hmac.compare_digest(hashlib.sha256(key.encode()).hexdigest(), digest)
                    and hmac.compare_digest(key, os.getenv("OPENAI_API_KEY", "").strip())
                    and os.getenv("SCOUT_ADZUNA_OPENAI_TRANSFER") == "1"
                    and os.getenv("SCOUT_ADZUNA_MODEL_TRANSFER") == "1")
    except (ValueError, TypeError):
        return False


_DEFAULT_MODEL = "gemini-3.5-flash-lite"


def data_root() -> Path:
    return Path(os.environ.get("SCOUT_DATA_DIR") or "data")


def live_disabled(directory: Path | None = None) -> bool:
    """Check the global switch and the effective workspace again before each attempt."""
    shared = bool(os.getenv("SCOUT_SHARED_ORIGIN", "").strip())
    root = data_root()
    return (
        os.getenv("SCOUT_DISABLE_LIVE") == "1"
        or os.getenv("SCOUT_PROFILE") in {"reviewer", "staging"}
        or (shared and os.getenv("SCOUT_SHARED_LIVE") != "1")
        or (root / "STOP_LIVE").exists()
        or (shared and (root / "shared" / "STOP_LIVE").exists())
        or (directory is not None and (directory / "STOP_LIVE").exists())
    )


def gemini_model(name: str) -> str:
    if not re.fullmatch(r"gemini-[a-z0-9][a-z0-9.-]{0,95}", name.strip()):
        raise ValueError("Set GEMINI_MODEL to a Gemini model ID.")
    return name.strip()


@dataclass(frozen=True)
class Limits:
    target: int = 50
    accepted: int = 300
    pages: int = 12
    pages_per_variant: int = 3
    page_size: int = 50
    jobs_calls: int = 18
    model_calls: int = 30
    batch_size: int = 50
    batch_chars: int = 45_000

    def __post_init__(self):
        if not 1 <= self.target <= self.accepted <= 300:
            raise ValueError("Use a target from one to the accepted-posting cap.")
        if min(self.pages, self.pages_per_variant, self.jobs_calls, self.model_calls) < 1:
            raise ValueError("Page and request allowances must be positive.")
        if not 1 <= self.page_size <= 50 or not 1 <= self.batch_size <= 50:
            raise ValueError("Use at most 50 results per page and 50 ads per batch.")
        if self.batch_chars < 1:
            raise ValueError("The batch payload allowance must be positive.")


@dataclass(frozen=True, repr=False)
class JobSettings:
    app_id: str
    app_key: str
    countries: frozenset[str]

    @classmethod
    def from_env(cls):
        load_dotenv()
        ident, key = (os.getenv(name, "").strip() for name in ("ADZUNA_APP_ID", "ADZUNA_APP_KEY"))
        countries = frozenset(code.strip().lower() for code in
                              os.getenv("ADZUNA_COUNTRIES", "us,gb,in").split(",") if code.strip())
        if not ident or not key or not countries:
            raise ValueError("Set Adzuna credentials and allowed countries.")
        return cls(ident, key, countries)


@dataclass(frozen=True, repr=False)
class ModelSettings:
    api_key: str
    model: str
    provider: ModelProvider = field(default="gemini", kw_only=True)

    @classmethod
    def from_env(cls, provider: ModelProvider = "gemini"):
        load_dotenv()
        if provider == "openai":
            key = os.getenv("OPENAI_API_KEY", "").strip()
            if not openai_authorized(key):
                raise ValueError("OpenAI requires confirmed non-billable access and job data permission.")
            model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip()
            if not re.fullmatch(r"gpt-[a-z0-9.-]{1,90}", model):
                raise ValueError("Set OPENAI_MODEL to a supported GPT model ID.")
            return cls(api_key=key, model=model, provider=provider)
        if provider != "gemini":
            raise ValueError("Unsupported model provider.")
        api_key = os.getenv("GEMINI_API_KEY", "").strip()
        if not api_key:
            raise ValueError("Set GEMINI_API_KEY in the local .env file.")
        return cls(api_key=api_key, model=gemini_model(os.getenv("GEMINI_MODEL") or _DEFAULT_MODEL))


@dataclass(frozen=True, repr=False)
class Settings(ModelSettings):
    app_id: str
    app_key: str
    countries: frozenset[str]
    data_dir: Path = Path("data")

    @classmethod
    def from_env(cls, provider: ModelProvider = "gemini"):
        model = ModelSettings.from_env(provider)
        jobs = JobSettings.from_env()
        return cls(api_key=model.api_key, model=model.model, provider=provider,
                   app_id=jobs.app_id, app_key=jobs.app_key, countries=jobs.countries)
