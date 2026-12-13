import logging
import math
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from html import unescape
from urllib.parse import urlsplit, urlunsplit

import httpx

from .config import live_disabled
from .contracts import Posting, ProviderPage, SearchQuery
from .ports import ProviderError


class _DropCredentialURLs(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        return not bool(re.search(r"[?&](?:app_id|app_key)=", record.getMessage(), re.IGNORECASE))


_credential_filter = _DropCredentialURLs()

HOSTS = {"adzuna.com", "www.adzuna.com", "adzuna.co.uk", "www.adzuna.co.uk",
         "adzuna.in", "www.adzuna.in", "adzuna.com.au", "www.adzuna.com.au"}
CURRENCIES = {"us": "USD", "gb": "GBP", "in": "INR", "ca": "CAD", "au": "AUD",
              "nz": "NZD", "de": "EUR", "fr": "EUR", "it": "EUR", "nl": "EUR",
              "es": "EUR", "at": "EUR", "be": "EUR", "pl": "PLN", "br": "BRL",
              "sg": "SGD", "za": "ZAR", "mx": "MXN", "ch": "CHF"}


def safe_source_url(value) -> str | None:
    if not isinstance(value, str) or len(value) > 2500:
        return None
    try:
        parts = urlsplit(value)
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"} or parts.netloc.lower() not in HOSTS:
        return None
    if not re.fullmatch(r"/(?:jobs/land/ad|details)/[0-9]+/?", parts.path):
        return None
    if any(char.isspace() or char in '<>()[]\\' for char in value):
        return None
    return urlunsplit(("https", parts.netloc.lower(), parts.path.rstrip("/"), "", ""))


def _plain(value, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    value = re.sub(
        r"</?(?:strong|em|b|i|p|br|div|span)\b[^>]*>", " ", unescape(value), flags=re.IGNORECASE
    )
    return " ".join(value.split())[:limit]


def _float(value) -> float | None:
    if isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if math.isfinite(parsed) else None


def parse_prediction(value) -> bool | None:
    if isinstance(value, (str, bool, int)):
        normalized = str(value).lower().strip()
        if normalized in {"0", "false"}:
            return False
        if normalized in {"1", "true"}:
            return True
    return None


def _retry_delay(value: str | None) -> float | None:
    if not value:
        return None
    value = value.strip()
    if value.isascii() and value.isdecimal():
        # Oversized numeric hints become infinity and exceed the search retry policy.
        return float(value)
    try:
        parsed = parsedate_to_datetime(value)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        return max(0.0, (parsed - datetime.now(UTC)).total_seconds())
    except (ValueError, TypeError, OverflowError):
        return None


class Adzuna:
    name = "Adzuna"

    def __init__(self, app_id: str, app_key: str, countries: frozenset[str], page_size=50,
                 transport: httpx.BaseTransport | None = None):
        self._app_id = app_id
        self._app_key = app_key
        logging.getLogger("httpx").addFilter(_credential_filter)
        self.countries = countries
        self.page_size = page_size
        self.client = httpx.Client(
            base_url="https://api.adzuna.com/v1/api/jobs/",
            headers={"Accept": "application/json"},
            timeout=httpx.Timeout(15, connect=5),
            follow_redirects=False,
            transport=transport,
        )

    def fetch_page(self, query: SearchQuery, page: int) -> ProviderPage:
        if live_disabled():
            raise ProviderError("live_disabled")
        if query.country not in self.countries or not re.fullmatch("[a-z]{2}", query.country):
            raise ProviderError("unsupported_country")
        try:
            response = self.client.get(
                f"{query.country}/search/{page}",
                params={
                    "app_id": self._app_id, "app_key": self._app_key,
                    "what": query.title,
                    **({} if query.country == "in" and query.location.casefold() == "india"
                       else {"where": query.location}),
                    "max_days_old": query.days, "results_per_page": self.page_size,
                },
            )
        except httpx.TimeoutException:
            raise ProviderError("jobs_timeout", transient=True) from None
        except httpx.RequestError:
            raise ProviderError("jobs_transport_error", transient=True) from None
        if response.status_code in {401, 403}:
            raise ProviderError("jobs_credentials")
        if response.status_code == 429:
            raise ProviderError("jobs_rate_limited", transient=True,
                                retry_after=_retry_delay(response.headers.get("Retry-After")))
        if response.status_code >= 500:
            raise ProviderError("jobs_unavailable", transient=True)
        if response.status_code != 200:
            raise ProviderError("jobs_bad_response")
        try:
            data = response.json()
        except ValueError:
            raise ProviderError("jobs_invalid_payload") from None
        if not isinstance(data, dict) or not isinstance(data.get("results"), list):
            raise ProviderError("jobs_invalid_payload")
        raw = data["results"]
        total = data.get("count")
        total = total if type(total) is int and total >= len(raw) else None
        postings = [posting for row in raw if (posting := self._parse(row, query.country))]
        unique_rows = len({posting.source_id for posting in postings})
        return ProviderPage(
            postings=postings, total=total, returned_rows=len(raw),
            invalid_rows=len(raw) - len(postings),
            exhausted=not raw or (page == 1 and total is not None and unique_rows >= total),
        )

    @staticmethod
    def _parse(row, country: str) -> Posting | None:
        if not isinstance(row, dict):
            return None
        source = row.get("id")
        if not isinstance(source, (str, int)) or type(source) is bool:
            return None
        source = str(source).strip()
        title = _plain(row.get("title"), 200)
        if not source or len(source) > 160 or not title:
            return None
        location = row.get("location")
        location = location if isinstance(location, dict) else {}
        area = location.get("area")
        locations = [_plain(value, 150) for value in area[:12]] if isinstance(area, list) else []
        display = _plain(location.get("display_name"), 200)
        company = row.get("company")
        employer = company.get("display_name") if isinstance(company, dict) else None
        period = row.get("salary_period")
        # The search examples expose amounts without a period. Retain unknown units for auditing.
        return Posting(
            posting_id=f"adzuna:{country}:{source}", source_id=f"{country}:{source}", title=title,
            description=_plain(row.get("description"), 2400), locations=[x for x in [*locations, display] if x],
            location_area=locations, location_display=display or None,
            employer=_plain(employer, 180) or None, posted_at=_plain(row.get("created"), 80) or None,
            contract_time=_plain(row.get("contract_time"), 40) or None,
            url=safe_source_url(row.get("redirect_url")),
            salary_min=_float(row.get("salary_min")), salary_max=_float(row.get("salary_max")),
            salary_predicted=parse_prediction(row.get("salary_is_predicted")),
            salary_currency=CURRENCIES.get(country),
            salary_period=period if period in ("annual", "monthly", "hourly") else None,
        )

    def close(self):
        self.client.close()
