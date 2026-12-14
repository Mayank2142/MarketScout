"""Construct and release the dependencies shared by the terminal and HTTP API."""

import os
from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from . import policy
from .adzuna import Adzuna
from .config import JobSettings, Limits, ModelProvider, Settings, live_disabled
from .fixtures import FixtureJobs, fixture_review
from .graph import catalog_intake, fixture_intake
from .models import ChatModels
from .policy import ADZUNA, model_transfer_allowed
from .search import SearchAdapters, fixture_select
from .service import RunService


class ProviderSetupError(ValueError):
    def __init__(self, code: str, detail: str = ""):
        super().__init__(code)
        self.code = code
        self.detail = detail


@dataclass
class Runtime:
    service: RunService
    resources: ExitStack

    def __enter__(self) -> RunService:
        return self.service

    def __exit__(self, *_):
        self.close()

    def close(self) -> None:
        self.resources.close()


def live_capabilities(*, assessment: bool = False, model_provider: ModelProvider = "gemini") -> dict:
    """Describe the full search path without making a provider request."""
    transfer = model_transfer_allowed(ADZUNA)
    required = assessment or os.getenv("SCOUT_ASSESSMENT_MODE") == "1"
    mode = "assessment" if required else model_provider if transfer else "local"
    error = None
    try:
        JobSettings.from_env()
        if required and not transfer:
            error = "Assessment mode needs clearance and SCOUT_ADZUNA_MODEL_TRANSFER=1."
        elif transfer or model_provider == "openai":
            Settings.from_env(model_provider)
    except ValueError as exc:
        error = str(exc)
    return {"execution_mode": mode, "model_review": transfer and not error,
            "live_configured": not error, "setup_error": error}


def open_runtime(
    directory: Path, *, live: bool, search: bool, report: bool = True, assessment: bool = False,
    model_provider: ModelProvider = "gemini",
    limits: Limits | None = None, reserve_outbound: Callable[[str], bool] | None = None,
) -> Runtime:
    if not live and not policy.OFFLINE_TESTS:
        raise ProviderSetupError("source_policy_denied", "Use --live for Adzuna. Fixtures are test-only.")
    search_adapters = None
    review = None
    if assessment and not (live and search and report):
        raise ProviderSetupError("assessment_requires_live_report")
    capabilities = None
    if live and search:
        capabilities = live_capabilities(assessment=assessment, model_provider=model_provider)
        if capabilities["setup_error"]:
            raise ProviderSetupError("configuration_required", capabilities["setup_error"])
    local_analysis = capabilities is not None and not capabilities["model_review"]
    # Leave headroom for structured evidence quotes within Gemini's output budget.
    limits = limits or (Limits(batch_size=15) if capabilities and capabilities["model_review"] else Limits())
    with ExitStack() as resources:
        if local_analysis:
            try:
                jobs = JobSettings.from_env()
            except ValueError as error:
                raise ProviderSetupError("configuration_required", str(error)) from None
            intake, countries, model = catalog_intake, jobs.countries, "local-title-v1"
            provider = Adzuna(jobs.app_id, jobs.app_key, countries, limits.page_size)
            resources.callback(provider.close)
            search_adapters = SearchAdapters(None, provider)
        elif live:
            try:
                settings = Settings.from_env(model_provider)
            except ValueError as error:
                raise ProviderSetupError("configuration_required", str(error)) from None
            try:
                chat = ChatModels(settings)
            except (TypeError, ValueError):
                raise ProviderSetupError("model_configuration_invalid") from None
            intake, countries, model = chat.intake, settings.countries, settings.model
            if search:
                provider = Adzuna(settings.app_id, settings.app_key, countries, limits.page_size)
                resources.callback(provider.close)
                search_adapters = SearchAdapters(chat.select, provider)
                review = chat.extract
        else:
            intake, countries, model = fixture_intake, FixtureJobs.countries, "phase2-fixture"
            if search:
                provider = FixtureJobs()
                search_adapters = SearchAdapters(fixture_select, provider)
                review = fixture_review
        def reserve(kind: str) -> bool:
            return not live_disabled(directory) and (reserve_outbound is None or reserve_outbound(kind))

        service = RunService(
            directory, intake, countries=countries, model_version=model, limits=limits,
            paid_intake=live, search_adapters=search_adapters,
            analysis_adapter=review if report else None,
            local_analysis=local_analysis and report, model_provider=model_provider,
            reserve_outbound=reserve if live else None,
        )
        resources.callback(service.close)
        return Runtime(service, resources.pop_all())
