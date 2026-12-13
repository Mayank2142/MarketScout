"""Interpret the same explicit constraints in the catalog and the model-backed graph."""

import re

from .adzuna import CURRENCIES
from .geography import US_REGIONS
from .grounding import normalized

_DAYS = re.compile(r"\b(\d{1,6})[ -]+days?\b")
_SENIORITY = re.compile(r"\b(senior|junior|mid|principal|staff|lead|sr|jr)\b")
_MODE = re.compile(r"\b(remote|hybrid|on[ -]?site)\b")
_CODES = "|".join(sorted(set(CURRENCIES.values())))
_CURRENCY = re.compile(rf"(?:^|[,;]\s*)({_CODES})(?=\s*(?:[,;.!]|$))", re.IGNORECASE)
_FILTER_PHRASES = {
    "remote": r"(?:work(?:ing)? from home|wfh|fully distributed|remote work)",
    "onsite": r"(?:office[ -]based|work(?:ing)? (?:from|in) (?:the )?office|in[ -]office)",
    "junior": r"(?:entry[ -]level|fresh graduate|new graduate|graduate level)",
    "mid": r"(?:mid[ -]level|intermediate level)",
}
_MONEY_NAMES = {
    "usd": r"(?:u\.?s\.?|american) dollars?",
    "inr": r"indian rupees?",
    "gbp": r"(?:british pounds?|pounds? sterling)",
    "eur": r"euros?",
    "cad": r"canadian dollars?",
    "aud": r"australian dollars?",
    "nzd": r"new zealand dollars?",
    "sgd": r"singapore dollars?",
    "chf": r"swiss francs?",
    "zar": r"south african rand",
}
_MONEY_CUE = (
    r"\b(?:(?:(?:please )?(?:report|show|display|quote|give|use|convert|express)(?: all)? )?"
    r"(?:salar(?:y|ies)|compensation|pay|wages?|amounts?|currency|figures?)"
    r"(?: (?:in|as|to|of|is|denominated in|reported in|shown in))?|"
    r"(?:please )?(?:use|report in|convert to|show in|display in|quote in))"
    r"(?:\s*[:=]\s*|\s+)"
)
_MONEY = re.compile(
    rf"(?:{_MONEY_CUE}(?P<code>{_CODES})|(?:{_MONEY_CUE})?(?P<name>{'|'.join(_MONEY_NAMES.values())}))\b",
    re.IGNORECASE,
)
_NUMBERS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
}
_DURATION = re.compile(
    r"\b(\d{1,5}|" + "|".join(_NUMBERS) + r")[ -]*(days?|weeks?|wks?)\b", re.IGNORECASE
)


def _filter_text(message: str) -> str:
    """Normalize phrases for evidence checks only. Keep the submitted text for the transcript."""

    def duration(match: re.Match) -> str:
        amount = int(match[1]) if match[1].isdigit() else _NUMBERS[match[1]]
        return f"{amount * (7 if match[2].startswith('w') else 1)} days"

    text = normalized(message)
    text = re.sub(r"\b(?:(?:past|last|previous) )?(?:a )?fortnight\b", "14 days", text)
    text = re.sub(
        r"\b(\d{1,5})[ -]*(?:hours?|hrs?|h)\b",
        lambda m: f"{int(m[1]) // 24} days" if int(m[1]) % 24 == 0 else m[0],
        text,
    )
    text = re.sub(r"\bposted within (?:the )?(?=(?:last |past )?\d+ days\b)", "", text)
    for value, pattern in _FILTER_PHRASES.items():
        text = re.sub(r"\b" + pattern + r"\b", value, text)

    def money(match: re.Match) -> str:
        code = match["code"] or next(
            k for k, pattern in _MONEY_NAMES.items() if re.fullmatch(pattern, match["name"])
        )
        return ", " + code + ","

    text = _MONEY.sub(money, text)
    text = re.sub(r"\b(?:past|last|previous) week\b", "7 days", text)
    text = re.sub(r"\b(?:past|last|previous) month\b", "30 days", text)
    text = re.sub(r"\b(?:salary|report|pay)\s+in\s*,", ",", text)
    return _DURATION.sub(duration, text)


_MODE_EXCLUSION = re.compile(
    r"\b(?:(?:not|except|without|exclude|excluding|no|never) (?:an? )?(?:fully |purely |any )?|non[ -]?)"
    r"(?:remote|hybrid|on[ -]?site)\b"
    r"|\b(?:remote|hybrid|on[ -]?site)\s+(?:work |roles? |jobs? )?(?:is |are )?(?:not|unacceptable|excluded)\b"
)
_MODE_RETRY = (
    "Which role, market and work arrangement should I use? Specify onsite, hybrid or remote, "
    "or request all arrangements. Include any other filters to keep."
)
_PARTIAL_DAY = re.compile(r"\b\d+[ -]*(?:hours?|hrs?|h)\b")
_DAY_RETRY = (
    "Which role, market and rolling whole-day period (1–90 days) should I use? "
    "Calendar dates cannot be searched exactly. Include any other filters to keep."
)
_LEVEL_RETRY = (
    "Which role, market and seniority should I use? Choose junior or all levels. "
    "A lack of required experience does not specify a job level. Include any other filters to keep."
)
_MONEY_RETRY = (
    "Which role, market and single reporting currency should I use? Specify an ISO code such as INR. "
    "Include any other filters to keep."
)


def _unsupported_constraint(text: str) -> str | None:
    if _MODE_EXCLUSION.search(text):
        return _MODE_RETRY
    if _PARTIAL_DAY.search(text) or re.search(
        r"\b(?:today|yesterday|this (?:week|month)|(?:since|after|before|on) \d{1,4}|"
        r"(?:last|past|previous) (?:[\w.]+ )?(?:months?|years?|weeks?|wks?))\b"
        r"|\b\d+\.\d+\s*days?\b",
        text,
    ):
        return _DAY_RETRY
    if re.search(
        r"\b(?:no (?:prior |previous )?experience|zero experience|experience (?:is )?not required)\b",
        text,
    ):
        return _LEVEL_RETRY
    if re.search(rf"\b(?:{_CODES})\s*,?\s+(?:and|or)\s+(?:{_CODES})\b", text, re.IGNORECASE):
        return _MONEY_RETRY
    if re.search(_MONEY_CUE + r"(?:[a-z]{3}\b|dollars?\b|pounds?\b|rupees?\b|[$£€₹])", text):
        return _MONEY_RETRY
    return None


def _explicit_filters(text: str) -> dict:
    filters = {}
    if match := _SENIORITY.search(text):
        filters["seniority"] = {"sr": "senior", "jr": "junior"}.get(match[1], match[1])
    if match := _MODE.search(text):
        filters["work_mode"] = "onsite" if match[1].startswith("on") else match[1]
    if match := _DAYS.search(text):
        filters["days"] = int(match[1])
    if match := _CURRENCY.search(text):
        filters["currency"] = match[1].upper()
    return filters


def filter_evidence(message: str, values: dict) -> dict[str, str]:
    """Keep original short spans only. Never copy an entire free-form request into a brief."""
    spans = {
        "currency": [_MONEY, re.compile(rf"\b(?:{_CODES})\b", re.IGNORECASE)],
        "days": [
            re.compile(
                r"\b(?:last|past|previous)\s+(?:week|month)\b|"
                r"\b(?:a )?fortnight\b|\b\d+[ -]*(?:hours?|hrs?|h)\b",
                re.IGNORECASE,
            ),
            re.compile(r"\b(?:past|last|previous)\s+" + _DURATION.pattern, re.IGNORECASE),
            _DURATION,
        ],
        "seniority": [re.compile(_SENIORITY.pattern, re.IGNORECASE)],
        "work_mode": [re.compile(_MODE.pattern, re.IGNORECASE)],
    }
    for key, pattern in _FILTER_PHRASES.items():
        name = "work_mode" if key in ("remote", "onsite") else "seniority"
        spans[name].insert(0, re.compile(r"\b" + pattern + r"\b", re.IGNORECASE))
    found = {}
    for name, value in values.items():
        if value is None:
            continue
        for pattern in spans[name]:
            for match in pattern.finditer(message):
                if _explicit_filters(_filter_text(match[0])).get(name) == value:
                    found[name] = match[0]
                    break
            if name in found:
                break
    return found


# Read jurisdiction suffixes at location boundaries only. "in" in ordinary prose is not Indiana.
_SUFFIX = re.compile(
    r"(?<=[a-z.])\s+("
    + "|".join(map(re.escape, sorted(US_REGIONS, key=len, reverse=True)))
    + r"|uk|gb|us|england|scotland|wales|northern ireland|united kingdom)"
    r"(?=\s*(?:[,;.!?]|$|\b(?:past|last|previous|remote|hybrid|onsite|salary|compensation|report|please)\b))",
    re.IGNORECASE,
)


def market_text(message: str) -> str:
    text = re.sub(r"\bu\.k\.", "UK", message, flags=re.IGNORECASE)
    text = re.sub(r"\bu\.s\.(?:a\.)?", "USA", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*[\[(]([^\[\]()]+)[\])]", r", \1,", text)
    text = re.sub(r",\s*,", ",", text).strip(" ,")

    def separate(match: re.Match) -> str:
        left = normalized(re.split(r"[,;]", text[: match.start()])[-1])
        if normalized(match[1]) in {"in", "or", "me", "us"} and not match[1].isupper():
            return match[0]
        if left in {"new", "west", "north", "south", "district of", "northern"}:
            return match[0]
        suffix = ", " if re.match(r"\s+\w", text[match.end() :]) else ""
        return ", " + match[1] + suffix

    return _SUFFIX.sub(separate, text)
