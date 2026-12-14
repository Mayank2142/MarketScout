"""Conservative compensation extraction and annual comparability."""

import math
import re
from dataclasses import dataclass

from .adzuna import CURRENCIES
from .contracts import Extraction, MarketBrief, PayBenchmark, Posting
from .durations import numeric_durations
from .geography import COUNTRIES, US_REGIONS
from .grounding import location_aliases, normalized

MIN_PAY_OBSERVATIONS = 5
MIN_COMPARISON_OBSERVATIONS = 15
MIN_COMPARABLE_PAY_COVERAGE = 0.5
PAY_LABELS = {"pay_q1": "First pay quartile", "pay_median": "Median annual pay", "pay_q3": "Third pay quartile"}
PAY_DISTRIBUTION_IDS = frozenset(PAY_LABELS)


def salary_guidance(benchmark: PayBenchmark, counts: dict[str, int]) -> str:
    """Explain what the pay sample supports using only publishable aggregates."""
    n = benchmark.observations
    if benchmark.status == "insufficient":
        if n >= MIN_PAY_OBSERVATIONS:
            return "The pay evidence could not be reconciled. Verify the source postings before setting a range."
        missing = MIN_PAY_OBSERVATIONS - n
        noun = "posting" if missing == 1 else "postings"
        advice = f"Verify at least {missing} more comparable base-pay {noun} in one currency before setting a range."
        checks = []
        if counts.get("pay_excluded_inclusive_package"):
            checks.append("Ask for fixed pay separately from bonuses and benefits.")
        if counts.get("pay_excluded_unverified_pay_market"):
            checks.append("Confirm which salary applies to the selected location.")
        if any(value and key.endswith(("_paid_months", "_paid_weeks", "_weekly_hours"))
               for key, value in counts.items()):
            checks.append("Confirm paid hours and the length of the working year.")
        if counts.get("pay_excluded_unverified_currency_or_period"):
            checks.append("Verify the currency and pay period with the employer.")
        return " ".join([advice, *checks])
    description = f"The range covers the middle half of {n} comparable annual base-pay observations."
    if counts.get("assumed_full_time_hours_ads"):
        return f"{description} Verify weekly hours before relying on the 2,080-hour annual estimate."
    if benchmark.status == "directional":
        return f"{description} Use it for initial research and verify local rates before setting an offer."
    return description


def comparable_benchmark(count: int, eligible: int, limited: bool) -> PayBenchmark:
    if count < MIN_PAY_OBSERVATIONS or count > eligible:
        status = "insufficient"
    elif limited or count < MIN_COMPARISON_OBSERVATIONS or count / eligible < MIN_COMPARABLE_PAY_COVERAGE:
        status = "directional"
    else:
        status = "supported"
    return PayBenchmark(status=status, observations=count, eligible=eligible)


def pay_benchmark(brief: MarketBrief) -> PayBenchmark:
    distribution = {item.id: item for item in brief.insights if item.id in PAY_DISTRIBUTION_IDS}
    median = distribution.get("pay_median")
    band = brief.recommendations.salary_band
    count = median.support_count if median else brief.run_notes.counts.get("comparable_pay_ads", 0)
    eligible = brief.run_notes.accepted_ads
    observed = next((item for item in brief.insights if item.id == "observed_postings"), None)
    status = "insufficient"
    if (median and median.value is not None and band and distribution.keys() == PAY_DISTRIBUTION_IDS
            and MIN_PAY_OBSERVATIONS <= count <= eligible
            and band.observations == count and median.denominator == eligible
            and len(set(median.posting_ids)) == count == len(median.posting_ids)
            and observed and len(set(observed.posting_ids)) == eligible == len(observed.posting_ids)
            and set(median.posting_ids).issubset(observed.posting_ids)
            and brief.run_notes.counts.get("comparable_pay_ads", count) == count
            and band.low <= median.value <= band.high
            and distribution["pay_q1"].value == band.low and distribution["pay_q3"].value == band.high
            and all(
                item.support_count == count and item.denominator == eligible
                and item.unit == median.unit and item.formula_version == median.formula_version
                and sorted(item.posting_ids) == sorted(median.posting_ids)
                for item in distribution.values()
            )
            and median.unit == f"{band.currency} per year"
            and (not brief.scope.currency or brief.scope.currency == band.currency)):
        return comparable_benchmark(
            count, eligible, brief.status == "partial" or median.confidence == "Low"
            or bool(brief.run_notes.counts.get("assumed_full_time_hours_ads")),
        )
    return PayBenchmark(status=status, observations=count, eligible=eligible)


_CURRENCY_CODES = frozenset(CURRENCIES.values())
_DOLLAR_CURRENCIES = frozenset({"USD", "CAD", "AUD", "NZD", "SGD"})
_CODES = "|".join(sorted(code.lower() for code in _CURRENCY_CODES))
_SYMBOLS = {
    "rs": "INR", "rs.": "INR", "us$": "USD", "ca$": "CAD", "c$": "CAD", "au$": "AUD", "a$": "AUD",
    "nz$": "NZD", "sg$": "SGD", "£": "GBP", "€": "EUR", "₹": "INR",
}
_CURRENCY = rf"(?:us\$|ca\$|au\$|nz\$|sg\$|c\$|a\$|[$£€₹]|rs\.?|{_CODES})"
_AMOUNT = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?"
_MAGNITUDE = r"(?:k|lakhs?|crores?)"
_PERIOD = (
    r"(?:lpa|per\s+(?:year|annum|month|hour)|/\s*(?:year|yr|annum|month|mo|hour|hr|h)"
    r"|p\.a|annually|yearly|monthly|hourly|a\s+(?:year|month|hour))"
)
_PAY = re.compile(
    rf"(?<![\w.,$€£₹+\-])"
    rf"(?:(?P<bound>up to|starting (?:at|from)|at least|at most|from|minimum|maximum|over|under)\s+)?"
    rf"(?P<currency>{_CURRENCY})?\s*(?P<low>{_AMOUNT})(?![\d,.]\d)"
    rf"(?:\s*(?P<low_magnitude>{_MAGNITUDE})\b)?"
    rf"(?:\s*(?:-|to|and)\s*(?P<high_currency>{_CURRENCY})?\s*"
    rf"(?P<high>{_AMOUNT})(?:\s*(?P<high_magnitude>{_MAGNITUDE})\b)?)?"
    r"(?P<plus>\+(?!\s*(?:bonus|commission|equity|benefits|stock)\b))?"
    rf"(?:\s*(?P<suffix_currency>{_CODES})\b)?"
    rf"(?:\s*(?P<period>{_PERIOD})\b)?(?![\w]|[.,]\d)"
)
_CUE = re.compile(
    r"\b(?P<qualifiers>(?:(?:min(?:imum)?|max(?:imum)?|starting|annual|yearly|monthly|hourly|base)\s+)*)"
    r"(?:salary|pay|compensation|rate|wages?)"
    r"(?:\s+(?:range|of|is|between|starts? at|minimum|maximum|floor|ceiling))*\s*[:=]?\s*$"
)
_LOWER = re.compile(r"\b(?:min(?:imum)?|floor|starts? at|starting|from|at least|over)\b")
_UPPER = re.compile(r"\b(?:max(?:imum)?|ceiling|up to|at most|under)\b")
_BOUND_TAIL = re.compile(
    r"^\s*(?:,\s*)?(?:\(\s*)?(?:(?P<lower>at (?:a |the )?(?:minimum|least)|starting(?: rate| salary)?|to start|min|and (?:up|above|higher|more)|or (?:more|greater|higher|above|better)|minimum|"
    r"(?:and )?upwards?)|(?P<upper>at (?:a |the )?(?:maximum|most)|up to|and (?:down|below)|or (?:less|lower|below)|max(?:imum)?))\b(?:\s*\))?"
    r"|^\s*(?P<open>\+)(?=\s*(?:[.,;!?]|$))"
)
_ALTERNATIVE = re.compile(
    rf"(?:\b(?:or|and|versus|vs\.?|to|alternatively)\b|[+/(-]|[,;]\s*(?={_CURRENCY}))\s*"
    rf"(?:(?:up to|from|at least)\s+)?(?:{_CURRENCY}\s*)?{_AMOUNT}"
    rf"(?:\s*{_MAGNITUDE})?(?:\s*{_PERIOD})?\b"
)
_SENTENCE_END = re.compile(r"[!?]|\.(?=\s|$)")
_NON_BASE = (
    r"(?:ctc|cost to company|total compensation|total pay|stock|rsus?|bonus(?:es)?|commission|ote|equity|allowance|relocation|budget|revenue|benefits?"
    r"|billing|billable|tax|interest|stipend|reimbursement|training|tuition|insurance|expenses?|incentives?|grants?)"
)
_NON_BASE_SUFFIX = re.compile(rf"^\s*(?:(?:in|for|towards?|of|as|a|an|annual)\s+)*{_NON_BASE}\b")
_BASE_SUFFIX = re.compile(r"^\s*(?:in |as )?(?:base )?(?:salary|pay|wages?)\b")
_CLAUSE_BREAK = re.compile(r"[;!?]|\.(?=\s|$)|,\s+|\b(?:plus|and)\b")
_NUMBER = r"\d+(?:\.\d+)?"
_HOUR_UNIT = r"(?:hours?|hrs?|h)"
_WEEK_UNIT = _HOUR_UNIT + r"\s*(?:(?:per|/|a|each)\s*(?:week|wk)|weekly|(?:work[ -]?)?week)\b"
_HOURS = re.compile(
    rf"(?:\b(?:schedule|hours|working hours)\s*[:=]\s*)?(?<![\d.])({_NUMBER})\s*-?\s*{_WEEK_UNIT}"
    rf"|\b{_HOUR_UNIT}\s*[:=]\s*({_NUMBER})\s*(?:per |a |each |/\s*)?(?:week|wk|weekly)\b"
    rf"|\b(?:weekly {_HOUR_UNIT}|{_WEEK_UNIT})\s*(?:[:=]|are|of)\s*({_NUMBER})"
    rf"(?:\s*{_HOUR_UNIT}\b)?(?![\d.]?\d|\s*(?:\+|-|to\b|or\b|/|per\b|minimum|maximum))"
)
_VARIABLE_HOURS = re.compile(
    rf"(?:{_NUMBER}\s*{_HOUR_UNIT}?\s*(?:-|to|or|and|/)\s*|"
    r"\b(?:up to|at least|at most|min(?:imum)?(?: of)?|max(?:imum)?(?: of)?|over|under|about|approximately)\s+)"
    rf"{_NUMBER}\s*-?\s*{_WEEK_UNIT}"
    rf"|{_NUMBER}\s*\+\s*{_WEEK_UNIT}"
    rf"|{_WEEK_UNIT}\s*(?:\+|(?:min(?:imum)?|max(?:imum)?|or more|or less|on average)\b)"
    r"|(?:per week|/wk|weekly)\s*(?:\+|(?:minimum|maximum|or more|or less|on average)\b)"
    r"|(?:per week|/wk|weekly)\s*,?\s+(?:(?:and|or|but|sometimes) )?\d+\s+(?:in|during|on)\b"
    r"|(?:week|wk|weekly)\s*,?\s+(?:but |or )?(?:up to|at least|sometimes|maximum|minimum)\s+\d+"
    r"|\b(?:variable|varying|irregular|fluctuating) (?:weekly )?hours\b"
    r"|\b(?:hours|schedule)\s+(?:(?:may|will|can)\s+)?(?:vary|varies|fluctuate|changes?)\b"
)
_SCHEDULE_HINT = re.compile(
    rf"\b{_NUMBER}\s*[-+]?\s*{_HOUR_UNIT}\b|\b(?:weekly|working|scheduled) hours\b"
    r"|\b(?:work[ -]?week|days?\s*(?:/|per |each |a )(?:wk|week))\b"
    r"|\b(?:hours?|hrs?|schedule)\s*(?:[:=]|per week|/wk|are\b|of work)"
    r"|\b(?:hours|hrs)\s+(?:a |each |every )?(?:week|day)\b|\b\d+\s+(?:per |days? a )week\b"
)


_PAID_WEEKS = re.compile(
    r"\b(?P<weeks>\d{1,3})\s*(?:"
    r"(?:paid |working )?(?:weeks?|wks?)\s*"
    r"(?:(?:per |a |each |every |/\s*)(?:year|yr)|annually|yearly|of (?:paid )?work per year)\b"
    r"|paid (?:weeks?|wks?)(?=\s*(?:[.,;!?]|$)))"
)
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_LIMITED_SCHEDULE = re.compile(
    r"\b(?:seasonal|temporary assignment|limited term|term[ -]time|(?:school|academic) (?:year|terms?|semesters?)|"
    r"(?:school|classes) (?:is |are )?in session|school days? only|semesters?|"
    r"(?:paid|payable|works?|working) (?:only )?(?:for |during |in )?(?:the )?"
    r"(?:(?:first|last|second|third|fourth) )?(?:quarter|spring|summer|winter|autumn|fall|\d+ days?)\b|"
    r"(?:only )?during (?:the )?(?:spring|summer|winter|autumn|fall)|"
    r"(?:summer|winter|spring|autumn|fall)[ -](?:only|contract|assignment|term)|"
    r"(?:half (?:of )?(?:the |a |each |every )?year|half-year|(?:first|last|second) half|during term|term only)|\d+[ -]days? (?:only|contract|assignment)|"
    r"(?:contract|assignment|term) (?:lasts |of |for |is )?(?:only )?\d+[ -]days?|"
    r"unpaid (?:break|leave)|"
    r"(?:\d+|few|several|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)[ -]"
    r"(?:(?:unpaid|paid|working) )?(?:weeks?|months?|wks?)\b|(?:weeks?|months?) (?:per|a|each) year)\b"
    rf"|\b{_MONTH}\s*(?:to|through|until|-)\s*{_MONTH}\b"
)
_INCLUSIVE = re.compile(
    r"^\s*(?:[.;]\s*(?:(?:(?:this|that|the|such) (?:amount|total|package|salary|figure|rate|sum)"
    r"|this|that|it|which) )?(?:already )?)?"
    r"[,(:-]?\s*(?:comprising\b|"
    rf"(?:with |plus )?(?:an? )?(?:{_CURRENCY}\s*{_AMOUNT}(?:\s*{_MAGNITUDE})? |\d+(?:\.\d+)?% )?"
    r"(?:annual |performance |variable )?(?:bonus(?:es)?|commissions?|equity|benefits?|tips|incentives?) "
    r"(?:(?:is|are) )?(?:already )?included\b|inc\.|incl\.|(?:includ(?:es?|ing)|inclusive(?: of)?|with(?:in)? (?:a |an )?"
    r"(?:bonus(?:es)?|commissions?|tips|equity|benefits?) included|of (?:which|this)|base (?:pay )?(?:plus|\+) (?:bonus|commission|variable pay)|"
    r"(?:bonus(?:es)?|commission|benefits?|equity|tips) (?:is |are )?(?:already )?included|all[ -]in|total (?:package|compensation)(?!\s*[:=]))\b)"
)
# A separate sentence can continue a rate table without repeating the salary heading.
_NEXT_RATE = re.compile(
    rf"^\s*(?:[.;]\s*)?(?:{_CURRENCY}\s*{_AMOUNT}(?:\s*{_MAGNITUDE})?"
    rf"(?:\s*{_PERIOD})?)\s+(?:for|in|at|within)\s+"
)


def _paid_weeks(text: str) -> tuple[int | None, str | None]:
    """An explicitly limited schedule must never silently become a 52-week job."""
    text = numeric_durations(text)
    text = re.sub(r"\b\d+ weeks? (?:of )?(?:paid )?(?:vacation|pto|holiday|annual leave)\b", "", text)
    text = re.sub(
        r"\bpaid for (?:only )?(\d{1,2}) (?:weeks?|wks?)(?=\s*(?:[.,;!?]|$))",
        r"\1 paid weeks", text,
    )
    matches = list(_PAID_WEEKS.finditer(text))
    values = {int(m["weeks"]) for m in matches}
    for m in matches:
        if re.search(r"(?:[.\d-]|-\s*|up to |at least |about |approx(?:imately)? |\bto |\bor |unpaid )$",
                     text[:m.start()]) or re.match(r"\s*(?:maximum|minimum|or \d+)", text[m.end():]):
            return None, "variable_paid_weeks"
    if len(values) > 1:
        return None, "conflicting_paid_weeks"
    if values:
        weeks = values.pop()
        # An explicit annual week count resolves a seasonal label. Further limits still matter.
        remainder = re.sub(r"\bseasonal\b", "", _PAID_WEEKS.sub("", text))
        if 1 <= weeks <= 52 and not _LIMITED_SCHEDULE.search(remainder):
            return weeks, None
        return None, "unverified_paid_weeks"
    if _LIMITED_SCHEDULE.search(text):
        return None, "unverified_paid_weeks"
    return None, None


def _weekly_hours(text: str) -> tuple[float | None, str | None]:
    """None without a reason means no schedule was given. Only that case permits an assumption."""
    text = numeric_durations(text)
    if _VARIABLE_HOURS.search(text):
        return None, "variable_weekly_hours"
    values = {float(value) for match in _HOURS.finditer(text) for value in match.groups() if value}
    if len(values) > 1:
        return None, "conflicting_weekly_hours"
    remaining = _HOURS.sub("", text)
    if values:
        # Some postings label shift times separately after an explicit weekly total.
        # Remove the heading only. Any further duration must still pass the same checks.
        remaining = re.sub(
            r"\b(?:hours|schedule)\s*:\s*(?=(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\b)",
            "", remaining,
        )
    if _SCHEDULE_HINT.search(remaining):
        return None, "unverified_weekly_hours"
    if not values:
        return None, None
    value = values.pop()
    return (value, None) if 1 <= value <= 80 else (None, "unverified_weekly_hours")


_PART_TIME = re.compile(r"\bpart[- ]time\b")
_FULL_TIME = re.compile(r"\bfull[- ]time\b")
_COMPONENTS = {
    "CTC": r"\b(?:ctc|cost to company)\b",
    "Total compensation": r"\b(?:total compensation|total pay|ote)\b",
    "Stock": r"\b(?:stock options?|equity|rsus?|stock grants?)\b",
    "Bonus": r"\b(?:bonus(?:es)?|commission|incentives?)\b",
}


def compensation_mentions(text: str) -> list[str]:
    snippet = normalized(text)
    return [label for label, pattern in _COMPONENTS.items() if re.search(pattern, snippet)]


@dataclass(frozen=True)
class PayEvidence:
    low: float | None
    high: float | None
    currency: str | None
    period: str | None
    source: str


@dataclass(frozen=True)
class PayObservation:
    disclosed: bool
    currency: str | None = None
    annual: float | None = None
    reason: str | None = None
    assumed_hours: bool = False
    weekly_hours: float | None = None
    paid_weeks: int | None = None
    paid_months: int | None = None
    source: str | None = None
    period: str | None = None


def _currency(label: str | None, country: str) -> str | None:
    if not label:
        return None
    if label == "$":
        local = CURRENCIES.get(country)
        return local if local in _DOLLAR_CURRENCIES else None
    return _SYMBOLS.get(label, label.upper())


def _period(text: str | None) -> str | None:
    if text is None:
        return None
    if text in {"lpa", "p.a"} or any(word in text for word in ("year", "annual", "annum")) or text.endswith("yr"):
        return "annual"
    if "month" in text or text.endswith("mo"):
        return "monthly"
    if "hour" in text or text.rstrip().endswith(("hr", "h")):
        return "hourly"
    return None


def _scaled(raw: str, magnitude: str | None) -> float:
    numeric = float(raw.replace(",", ""))
    if magnitude == "k":
        return numeric * 1000
    if magnitude in ("crore", "crores"):
        return numeric * 10_000_000
    if magnitude:
        return numeric * 100_000
    return numeric


def _match_pay(match: re.Match[str], snippet: str, country: str) -> tuple[PayEvidence, str] | None:
    # Strip leading whitespace that came from the optional currency in the pattern.
    start = match.start() + len(match.group(0)) - len(match.group(0).lstrip())
    left = snippet[max(0, start - 65):start]
    cue = _CUE.search(left)
    period_token = match["period"]
    suffix = snippet[match.end():]
    base_suffix = _BASE_SUFFIX.match(suffix)
    if _NON_BASE_SUFFIX.search(suffix) and not (cue and _INCLUSIVE.match(suffix)):
        return None
    clause = _CLAUSE_BREAK.split(snippet[:start])[-1].strip()
    if re.search(rf"\b{_NON_BASE}\b", clause) and not (cue and "base" in cue[0]):
        return None
    # Job metadata can end immediately before a complete currency/period claim.
    metadata = re.search(r"\b(?:full[ -]?time|permanent)\s*[:|/-]?\s*$", left)
    if metadata and period_token and match["currency"]:
        clause = ""
    # Accept standalone pay lines. A period alone cannot classify money in prose.
    if cue and cue[0].strip(" :=") == "rate":
        return None
    if not cue and not base_suffix and (not period_token or clause):
        return None

    labels = {
        label for label in (match["currency"], match["high_currency"], match["suffix_currency"])
        if label
    }
    if labels & {"rs", "rs."} and country != "in":
        return None
    currencies = {_currency(label, country) for label in labels if label != "$"}
    if len(currencies) > 1:
        return None
    currency = next(iter(currencies), _currency("$", country) if "$" in labels else None)
    if "$" in labels and currency and currency not in _DOLLAR_CURRENCIES:
        return None
    low_mag, high_mag = match["low_magnitude"], match["high_magnitude"]
    for amount in (match["low"], match["high"]):
        if amount and "," in amount:
            digits = amount.split(".")[0]
            if not re.fullmatch(r"\d{1,3}(?:,\d{3})+", digits) and not (
                country == "in" and re.fullmatch(r"\d{1,2}(?:,\d{2})+,\d{3}", digits)
            ):
                return None
    if any(mag and mag != "k" for mag in (low_mag, high_mag)):
        if currency not in (None, "INR") or country != "in":
            return None
        currency = "INR"
    if period_token == "lpa":
        if low_mag or high_mag or currency not in (None, "INR"):
            return None
        currency = currency or ("INR" if country == "in" else None)
        low_mag = high_mag = "lakh"

    high_raw = match["high"]
    low_raw = match["low"]
    if high_raw:
        if not low_mag and high_mag and _scaled(low_raw, None) < 1000:
            low_mag = high_mag
        if low_mag and not high_mag and _scaled(high_raw, None) < 1000:
            high_mag = low_mag
    low = _scaled(low_raw, low_mag)
    high = _scaled(high_raw, high_mag) if high_raw else low
    if not (math.isfinite(low) and math.isfinite(high) and 0 < low <= high):
        return None

    cue_period = re.search(r"\b(?:annual|yearly|monthly|hourly)\b", cue[0]) if cue else None
    unit = _period(cue_period[0]) if cue_period else None
    period = _period(period_token) or unit
    if unit and unit != period:
        period = None
    # A bare duration or quantity is insufficient without a salary cue or a currency-like unit.
    if not cue and not base_suffix and not (labels or period_token == "lpa" or low_mag and currency == "INR"):
        return None
    prefix = (cue[0] if cue else "") + " " + (match["bound"] or "")
    tail = _BOUND_TAIL.match(suffix)
    lower = bool(_LOWER.search(prefix) or match["plus"] or tail and (tail["lower"] or tail["open"]))
    upper = bool(_UPPER.search(prefix) or tail and tail["upper"])
    if upper:
        low = None
    if lower:
        high = None
    quote_start = max(0, start - 65) + cue.start() if cue else start
    quote_end = match.end() + (tail.end() if tail else base_suffix.end() if base_suffix else 0)
    return PayEvidence(low, high, currency, period, "text"), snippet[quote_start:quote_end].strip()


def _claims(text: str, country: str) -> tuple[dict[PayEvidence, str], bool]:
    """An alternative can inherit the first salary cue. Never select just the first location's rate."""
    snippet = normalized(text)
    options: dict[PayEvidence, str] = {}
    conflict = False
    for match in _PAY.finditer(snippet):
        parsed = _match_pay(match, snippet, country)
        if not parsed:
            continue
        evidence, quote = parsed
        suffix = snippet[match.end():]
        tail, *following = _SENTENCE_END.split(suffix, maxsplit=1)
        continuation = following[0] if following else ""
        other_rate = _NEXT_RATE.match(continuation)
        if other_rate and not _NON_BASE_SUFFIX.match(continuation[other_rate.end():]):
            conflict = True
        if match["high"] and re.search(r"\band\b", match[0]) and re.search(
            r"\b(?:cities|markets|locations|regions|offices|states|grades|levels)\b", tail
        ):
            conflict = True
        for alternative in _ALTERNATIVE.finditer(tail):
            # A second monetary amount can inherit the pay cue across a location or grade.
            # Don't confuse "and 3 years of experience" with an alternative salary.
            if not re.search(rf"{_CURRENCY}|\d{_MAGNITUDE}\b|{_PERIOD}|\d{{4}}|\d,\d{{3}}", alternative[0]):
                continue
            if not _NON_BASE_SUFFIX.match(tail[alternative.end():]):
                conflict = True
        if len(quote) <= 200:
            options.setdefault(evidence, quote)
        else:
            conflict = True
    return options, conflict or len(options) > 1


def explicit_pay(text: str, country: str) -> tuple[PayEvidence, str] | None:
    """Keep a single unambiguous base-pay claim. Quotes use the normalized source text."""
    options, conflict = _claims(text, country)
    return next(iter(options.items())) if options and not conflict else None


def _provider_pay(posting: Posting) -> PayEvidence | None:
    if posting.salary_predicted is not False:
        return None
    low, high = posting.salary_min, posting.salary_max
    amounts = [value for value in (low, high) if value is not None]
    if not amounts or any(not math.isfinite(value) or value <= 0 for value in amounts):
        return None
    if low is not None and high is not None and low > high:
        return None
    currency = (posting.salary_currency or "").upper()
    return PayEvidence(
        low, high, currency if currency in _CURRENCY_CODES else None,
        posting.salary_period, "provider",
    )


_PAID_MONTHS = re.compile(
    r"\b(?:paid|payable) (?:only )?for (?:only )?(?:(\d{1,2}) months (?:each|per|a) year|"
    r"(?:exactly )?(?:the )?(?:(?:first|last|second|third|fourth) )?(half|quarter) "
    r"(?:of )?(?:the |a |each |every )?year)(?=[.,;]|$)"
)


def _paid_months(text: str) -> int | None:
    """A calendar span alone does not show which months are paid."""
    schedule = numeric_durations(text)
    explicit = _PAID_MONTHS.search(schedule)
    if explicit:
        count = int(explicit[1]) if explicit[1] else {"half": 6, "quarter": 3}[explicit[2]]
        remainder = _PAID_MONTHS.sub("", schedule, count=1)
        if _LIMITED_SCHEDULE.search(remainder):
            return None
        return count if 1 <= count <= 12 else None
    weeks, problem = _paid_weeks(schedule)
    return 12 if not problem and weeks in (None, 52) else None


def _annual_bounds(
    evidence: PayEvidence, posting: Posting,
) -> tuple[tuple[float, float] | None, str | None, bool]:
    if evidence.low is None or evidence.high is None:
        return None, "one_sided", False
    if not evidence.period or not evidence.currency:
        return None, "unverified_currency_or_period", False
    contract = normalized(posting.contract_time or "").replace("_", " ")
    text = normalized(posting.description)
    if _PART_TIME.search(contract) or _PART_TIME.search(text):
        return None, "part_time", False
    factor = 1.0
    assumed = False
    if evidence.period == "monthly":
        months = _paid_months(text)
        if months is None:
            return None, "unverified_paid_months", False
        factor = float(months)
    elif evidence.period == "hourly":
        weeks, issue = _paid_weeks(text)
        if issue:
            return None, issue, False
        if not (_FULL_TIME.search(contract) or _FULL_TIME.search(text)):
            return None, "hourly_schedule_unverified", False
        # A written hours estimate must have an explicit paid duration. Never combine
        # inferred hours with the default full-year multiplier.
        if weeks is None and _HOURS.search(numeric_durations(text)) and not _HOURS.search(text):
            return None, "unverified_weekly_hours", False
        hours, problem = _weekly_hours(text)
        if problem:
            return None, problem, False
        if weeks is not None and hours is None:
            return None, "unverified_weekly_hours", False
        assumed = hours is None
        factor = 2080.0 if hours is None else hours * (weeks or 52)
    low = evidence.low * factor
    high = evidence.high * factor
    if not (math.isfinite(low) and math.isfinite(high)):
        return None, "invalid_annual_amount", False
    return (low, high), None, assumed


_PACKAGE_LABEL = re.compile(r"^\s*(?:\(|,|-)\s*(?:ctc|cost[ -]to[ -]company|total compensation)\b(?!\s*[:=])")
_RATE_PLACE = re.compile(
    r"^\s*(?:\(\s*(?:(?:for|in|within|at)\s+)?|(?:for|in|within|at)\s+)(?:the )?([a-z][a-z' -]{0,55}?)(?=\s*(?:[.,;:!?)]|$|"
    r"\bonly\b|\bplus\b|\band\b|\bor\b|\bwith\b))"
)
_RATE_LABEL = re.compile(rf"^[.;,]?\s*[a-z][a-z' -]{{1,40}}(?:\s+pays?|\s*:)\s*{_CURRENCY}\s*{_AMOUNT}")
_NON_MARKET = re.compile(r"^(?:annual|base|full[ -]time|part[ -]time|this (?:role|job|position)|cash|salary|pay|"
                         r"half |per |up to |the first |[a-z]+ (?:weeks?|months?))\b")


_RATE_REGION = re.compile(
    r"^(?:,\s*|\s+|\s*\()(" + "|".join(sorted(US_REGIONS, key=len, reverse=True))
    + r")(?=\s*(?:[,.;:!?)]|$|\bonly\b|\bplus\b|\bwith\b))"
)


_COUNTRY_NAMES = {name for names in COUNTRIES.values() for name in names if len(name) > 2}
_COUNTRY_SUFFIX = re.compile(
    r"^\s*,\s*(" + "|".join(sorted(_COUNTRY_NAMES, key=len, reverse=True)) + r")\b"
)
_PREFIX_MARKET = re.compile(
    r"(?:^|[.;!?]\s*)(?:for |in )?([a-z][a-z' -]{1,35}?)(?:,\s*([a-z]{2,20}))?"
    r"(?: only)?\s*[:,]\s*$"
)
_FOLLOWING_MARKET = re.compile(
    r"^\s*[.;]\s*(?:(?:(?:this|the|that) (?:rate|salary|pay|amount|range) "
    r"(?:applies |is )?(?:only )?(?:to|for|in) )([a-z][a-z' -]{1,40}?)(?: only)?"
    r"|([a-z][a-z' -]{1,40}?) (?:applicants|residents|candidates) only)(?=[.!?;,]|$)"
)
_PACKAGE_CONTEXT = re.compile(
    r"^\s*[,.;(:-]?\s*(?:"
    r"(?:this |that |it )?(?:is )?(?:the )?(?:total |annual )?(?:ctc|cost[ -]to[ -]company)(?!\s*[:=])\b|"
    r"of (?:that|the (?:total|amount|salary))\b|"
    r"(?:(?:with|including|includes|plus) )?(?:an? )?(?:\d+(?:\.\d+)?% )?(?:is )?variable (?:pay|component)\b|"
    r"(?:base|fixed)(?: pay| salary)? (?:is |of )?[$\d]|"
    r"\d+(?:\.\d+)?\s*(?:lpa |lakhs? )?(?:fixed|variable)\b)"
)
_CHANGED_RATE = re.compile(
    rf"^\s*[.;,]\s*[^.;!?]{{0,50}}\b(?:rises?|increases?|changes?|drops?|adjusted) to\s*{_CURRENCY}?\s*{_AMOUNT}"
)


def _market_qualifiers(prefix: str, suffix: str, markets: set[str], country: str) -> bool:
    """A restriction can introduce a pay line, qualify its amount, or follow it."""
    def matches(value: str) -> bool:
        value = value.strip()
        if country == "us":
            value = US_REGIONS.get(value, value)
        return value in markets

    before = _PREFIX_MARKET.search(prefix)
    if (before and (before[0].lstrip(".;!? ").startswith(("for ", "in ")) or " only" in before[0])
            and not all(matches(part) for part in before.groups() if part)):
        return False
    after = _FOLLOWING_MARKET.match(suffix)
    return not after or matches(after[1] or after[2])


def _pay_context(
    text: str, claims: dict[PayEvidence, str], posting: Posting, country: str, location: str | None,
) -> str | None:
    """Keep the pay quote intact and verify qualifications outside its numeric span."""
    if not claims:
        return None
    places = [location] if location else posting.locations + posting.location_area
    markets = {name for place in places for part in place.split(",") for name in location_aliases(part)}
    markets.update(COUNTRIES.get(country, {country}))
    if country == "us":
        markets = {US_REGIONS.get(p, p) for p in markets}
    for quote in claims.values():
        for match in re.finditer(re.escape(quote), text):
            suffix = text[match.end():]
            if not _market_qualifiers(text[:match.start()], suffix, markets, country):
                return "unverified_pay_market"
            if _CHANGED_RATE.match(suffix):
                return "conflicting_pay_claims"
            if _INCLUSIVE.match(suffix) or _PACKAGE_LABEL.match(suffix) or _PACKAGE_CONTEXT.match(suffix):
                return "inclusive_package"
            place = _RATE_PLACE.match(suffix)
            if not place or _NON_MARKET.match(place[1]):
                continue
            region = place[1].strip()
            if country == "us":
                # A city and postal code can be written without a comma.
                city, _, state = region.rpartition(" ")
                if city and region not in US_REGIONS and state in US_REGIONS:
                    if US_REGIONS[state] not in markets:
                        return "unverified_pay_market"
                    region = city
                region = US_REGIONS.get(region, region)
            if region not in markets:
                return "unverified_pay_market"
            rest = suffix[place.end():].removeprefix(" only")
            # An identical city name does not establish the jurisdiction of this rate.
            if country == "us" and (state := _RATE_REGION.match(rest)):
                if US_REGIONS[state[1]] not in markets:
                    return "unverified_pay_market"
                rest = rest[state.end():]
            if (nation := _COUNTRY_SUFFIX.match(rest)) and nation[1] not in COUNTRIES.get(country, set()):
                return "unverified_pay_market"
            rest = rest.lstrip(" )")
            if _RATE_LABEL.match(rest):
                return "conflicting_pay_claims"
            if _INCLUSIVE.match(rest) or _PACKAGE_CONTEXT.match(rest):
                return "inclusive_package"
    return None


def observe_pay(
    posting: Posting, extraction: Extraction, country: str, *, location: str | None = None,
) -> PayObservation:
    sources: list[PayEvidence] = []
    claims, conflict = _claims(posting.description, country)
    text = normalized(posting.description)
    if conflict:
        return PayObservation(True, reason="conflicting_pay_claims", source="text")
    if reason := _pay_context(text, claims, posting, country, location):
        return PayObservation(True, reason=reason, source="text")
    if claims:
        claim, quote = next(iter(claims.items()))
        submitted = normalized(extraction.pay_quote or "")
        if quote in submitted and submitted in normalized(posting.description):
            sources.append(claim)
        elif claim.low is None or claim.high is None:
            return PayObservation(True, claim.currency, reason="one_sided", source="text", period=claim.period)
    if provider := _provider_pay(posting):
        # Structured values have no component breakdown. Do not assume a package is base pay.
        if compensation_mentions(posting.description) and not sources:
            return PayObservation(False, reason="base_pay_unverified", period=provider.period)
        sources.append(provider)
    if not sources:
        return PayObservation(False, reason="pay_not_verified")

    evaluated = [(item, *_annual_bounds(item, posting)) for item in sources]
    for item, _, failure, _ in evaluated:
        if failure and (failure.endswith(("_weekly_hours", "_paid_weeks", "_paid_months")) or item.source == "text" and failure == "one_sided"):
            # Structured amounts cannot resolve missing endpoints or schedule uncertainty.
            return PayObservation(True, item.currency, reason=failure, source=item.source, period=item.period)
    comparable = [entry for entry in evaluated if entry[1] is not None]
    if len(comparable) == 2:
        first, second = comparable
        first_bounds, second_bounds = first[1], second[1]
        assert first_bounds is not None and second_bounds is not None
        same_currency = first[0].currency == second[0].currency
        if not same_currency or max(first_bounds[0], second_bounds[0]) > min(
            first_bounds[1], second_bounds[1]
        ):
            return PayObservation(True, reason="conflicting_pay_sources")
    if comparable:
        item, bounds, _, assumed = comparable[0]
        assert bounds is not None
        return PayObservation(
            True, item.currency, bounds[0] / 2 + bounds[1] / 2,
            weekly_hours=_weekly_hours(text)[0] if item.period == "hourly" else None,
            paid_months=_paid_months(text) if item.period == "monthly" else None,
            paid_weeks=(_paid_weeks(text)[0] or 52) if item.period == "hourly" and not assumed else None,
            assumed_hours=assumed, source=item.source, period=item.period,
        )
    item, _, reason, _ = evaluated[0]
    return PayObservation(True, item.currency, reason=reason, source=item.source, period=item.period)
