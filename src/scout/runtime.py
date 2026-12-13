"""Construct and release the dependencies shared by the terminal and HTTP API."""

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from .adzuna import Adzuna
from .config import Limits, Settings
from .fixtures import FixtureJobs, fixture_review
from .graph import fixture_intake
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


def open_runtime(
    directory: Path, *, live: bool, search: bool, report: bool = True,
    limits: Limits | None = None, reserve_outbound: Callable[[str], bool] | None = None,
) -> Runtime:
    limits = limits or Limits()
    search_adapters = None
    review = None
    with ExitStack() as resources:
        if live:
            try:
                settings = Settings.from_env()
            except ValueError as error:
                raise ProviderSetupError("configuration_required", str(error)) from None
            if search and report and not model_transfer_allowed(ADZUNA):
                raise ProviderSetupError(
                    "model_transfer_not_permitted",
                    "Full live reports require clearance for sending provider evidence to the model.",
                )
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
        service = RunService(
            directory, intake, countries=countries, model_version=model, limits=limits,
            paid_intake=live, search_adapters=search_adapters,
            analysis_adapter=review if report else None,
            reserve_outbound=reserve_outbound if live else None,
        )
        resources.callback(service.close)
        return Runtime(service, resources.pop_all())
