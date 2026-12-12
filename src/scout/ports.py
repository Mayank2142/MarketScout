from typing import Protocol

from .contracts import ProviderPage, SearchQuery


class ProviderError(Exception):
    def __init__(
        self, code: str, *, transient: bool = False, retry_after: float | None = None
    ):
        self.code = code
        self.transient = transient
        self.retry_after = retry_after
        super().__init__(code)


class JobProvider(Protocol):
    name: str
    countries: frozenset[str]

    def fetch_page(self, query: SearchQuery, page: int) -> ProviderPage: ...

    def close(self) -> None: ...
