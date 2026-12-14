"""Interpret the same explicit constraints in the catalog and the model-backed graph."""

import re

from .adzuna import CURRENCIES
from .durations import DURATION_COUNT, duration_count, numeric_durations
from .geography import US_REGIONS
from .grounding import normalized

_DAYS = re.compile(r"\b(\d{1,6})[ -]+days?\b")
_SENIORITY = re.compile(r"\b(senior|junior|mid|principal|staff|lead|sr|jr|intern)\b")
_MODE = re.compile(r"\b(remote|hybrid|on[ -]?site)\b")
_CODES = "|".join(sorted(set(CURRENCIES.values())))
_CURRENCY = re.compile(rf"(?:^|[,;]\s*)({_CODES})(?=\s*(?:[,;.!]|$))", re.IGNORECASE)
_FILTER_PHRASES = {
    "remote": r"(?:100% work from home|home[ -]based|work(?:ing)? remotely|work(?:ing)?[ -]from[ -]home|wfh|fully distributed|remote work)",
    "onsite": r"(?:wfo|in[ -]person|on[ -]premises|office only|office[ -]based|(?:must )?work(?:ing)? (?:from|in|at) (?:the )?office|in[ -]office)",
    "junior": r"(?:entry[ -]level|fresh graduates?|(?:new|recent) grad(?:uate)?s?|(?:for )?freshers?|graduate level)",
    "intern": r"(?:internships?|interns)",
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
    r"(?:salar(?:y|ies)|compensation|pay|wages?|amounts?|currency|figures?|results?)"
    r"(?: (?:in|as|to|of|is|using|should be|must be|denominated in|reported in|shown in|expressed in|should be in|must be in|to be in))?|"
    r"(?:please )?(?:use|report in|convert to|show in|display in|quote in))"
    r"(?:\s*[:=]\s*|\s+)"
)
_CURRENCY_FIRST = re.compile(
    rf"\b({_CODES})(?:[ -]denominated)?\s+(?:salar(?:y|ies)|pay|compensation|wages?|figures?|amounts?)\b",
    re.IGNORECASE,
)
_MONEY = re.compile(
    rf"(?:(?:{_MONEY_CUE}|\bin\s+)(?P<code>{_CODES})|(?:{_MONEY_CUE})?(?P<name>{'|'.join(_MONEY_NAMES.values())}))\b",
    re.IGNORECASE,
)
_DURATION = re.compile(rf"\b({DURATION_COUNT})[ -]*(?:calendar )?(days?|d|weeks?|wks?|w)\b", re.IGNORECASE)

# Classify non-search intervals before converting the remaining durations to posting ages.
_COUNT_UNIT = r"\d+[ -]*(?:days?|weeks?|wks?|hours?|hrs?|months?)\b"
_NON_POSTING_TIME = re.compile(
    rf"\b{_COUNT_UNIT}'?\s+(?:(?:of )?(?:paid |unpaid )?(?:pto|vacation|(?:annual |sick |parental |maternity |paternity |medical )?leave|time off|holidays?)|"
    r"(?:of )?(?:remote work|working remotely|work from home)(?: weekly| per week)?|"
    r"(?:a|per|each|every) (?:week|month|quarter)|(?:working |work[ -]?)week|"
    r"(?:in|at|from) (?:the )?office|on[ -]?site|at home|remote|contract|assignment|probation(?:ary)?(?: period)?|"
    r"notice(?: period)?|(?:of|after|from|before|for) (?:the )?(?:hire|hiring|joining|start date|onboarding))\b"
    rf"|\b(?:applications? (?:close|end|due)|apply|deadline|probation(?:ary)?(?: period)?|"
    r"contract(?: lasts)?|assignment|notice period|start|join|onboard|hire|hiring)"
    rf"(?: within| in| of| for| is|:)?\s+{_COUNT_UNIT}"
    r"|\b\d+[ -](?:paid|working) weeks?\b"
    rf"|\b{_COUNT_UNIT}\s*(?:/|per |each |a )(?:wk|week|year|yr)\b"
)


def _filter_text(message: str) -> str:
    """Normalize phrases for evidence checks only. Keep the submitted text for the transcript."""

    def duration(match: re.Match) -> str:
        amount = duration_count(match[1])
        return f"{amount * (7 if match[2].startswith('w') else 1)} days"

    text = numeric_durations(normalized(message))
    if re.search(r"\bhybrid\b", text):
        # The office cadence describes the hybrid arrangement, not a second mode.
        text = re.sub(
            r"\b\d+ days? (?:a|per|each|every) (?:week|month|quarter) "
            r"(?:on[ -]?site|in (?:the )?office|remote(?:ly)?)\b", " ", text,
        )
    text = _NON_POSTING_TIME.sub(" ", text)
    text = re.sub(r"\b(?:(?:past|last|previous) )?(?:a )?fortnight\b", "14 days", text)
    text = re.sub(
        r"\b(\d{1,5})[ -]*(?:hours?|hrs?|h)\b",
        lambda m: f"{int(m[1]) // 24} days" if int(m[1]) % 24 == 0 else m[0],
        text,
    )
    text = re.sub(r"\b(?:posted|postings) (?:in |within )?(?:the )?(?=(?:past|previous|last) )", "", text)
    text = re.sub(r"\bposted within (?:the )?(?=(?:last |past )?\d+ days\b)", "", text)
    for value, pattern in _FILTER_PHRASES.items():
        text = re.sub(r"\b" + pattern + r"\b", value, text)

    def money(match: re.Match) -> str:
        code = match["code"] or next(
            k for k, pattern in _MONEY_NAMES.items() if re.fullmatch(pattern, match["name"])
        )
        return ", " + code + ","

    text = _CURRENCY_FIRST.sub(r", \1,", text)
    text = _MONEY.sub(money, text)
    text = re.sub(rf"\b({_CODES}) only\b", r", \1,", text, flags=re.IGNORECASE)
    text = re.sub(r",\s*please\b", ",", text)
    text = re.sub(r"\bi want (?:the )?(?=,)", "", text)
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


_MONTH_NAME = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_CALENDAR = re.compile(
    rf"\b(?:posted |postings? )?(?:year to date|(?:in |during )?{_MONTH_NAME} \d{{4}}|"
    rf"between {_MONTH_NAME} \d{{1,2}} and (?:{_MONTH_NAME} )?\d{{1,2}}(?:,? \d{{4}})?)\b|"
    r"\b(?:(?:posted |postings? )?(?:in |from |during )?(?:the )?(?:last |past |previous )?"
    rf"{DURATION_COUNT}\s+(?:business|working) days?|(?:in |during )?q[1-4](?:\s+\d{{4}})?|"
    r"(?:posted |postings? )?this (?:calendar )?(?:year|quarter)|(?:last|previous) quarter)\b(?: only)?"
)
_CALENDAR_RETRY = "Which rolling period should replace the calendar limit? Give 1–90 days, for example 14 days."


def _unsupported_constraint(text: str) -> str | None:
    if _MODE_EXCLUSION.search(text):
        return _MODE_RETRY
    if _CALENDAR.search(text):
        return _CALENDAR_RETRY
    if _PARTIAL_DAY.search(text) or re.search(
        r"\b(?:today|yesterday|this (?:week|month)|(?:since|after|before|on) (?:last )?(?:mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?)|"
        r"(?:since|after|before|on) (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*|(?:since|after|before|on) \d{1,4}|"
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
        "currency": [_CURRENCY_FIRST, _MONEY, re.compile(rf"\b(?:{_CODES})\b", re.IGNORECASE)],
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
    r"(?=\s*(?:[,;.!?]|$|\b(?:usa|united states|only|past|last|previous|remote|hybrid|onsite|salary|compensation|report|please)\b))",
    re.IGNORECASE,
)


def market_text(message: str) -> str:
    text = re.sub(r"\bu\.k\.", "UK", message, flags=re.IGNORECASE)
    text = re.sub(r"\bu\.s\.(?:a\.)?", "USA", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*[\[(]([^\[\]()]+)[\])]", r", \1,", text)
    text = re.sub(r",\s*,", ",", text).strip(" ,")
    # Separate trailing national modifiers without treating the word "us" as a country.
    text = re.sub(r"(?<=\w)\s+(?=USA\b|US\b|United States\b)", ", ", text)
    text = re.sub(r"(?i)\b(" + "|".join(US_REGIONS) + r"|uk|gb|usa|us)\s+only(?=\s*(?:[,;.!?]|$))", r"\1", text)
    text = re.sub(r"(?i)\b(?:all of|across|throughout|the (?:entire|whole) state of) (?:the )?"
                  r"(" + "|".join(US_REGIONS) + r")(?=\s*(?:[,;.!?]|$))", r"\1 statewide", text)

    text = re.sub(r"(?i)\b(" + "|".join(US_REGIONS) + r"),\s*statewide\b", r"\1 statewide", text)

    def separate(match: re.Match) -> str:
        left = normalized(re.split(r"[,;]", text[: match.start()])[-1])
        if normalized(match[1]) in {"in", "or", "me", "us"} and not match[1].isupper():
            return match[0]
        if left in {"new", "west", "north", "south", "district of", "northern"}:
            return match[0]
        suffix = ", " if re.match(r"\s+\w", text[match.end() :]) else ""
        return ", " + match[1] + suffix

    return _SUFFIX.sub(separate, text)


def statewide_reply(value: str, inherited: str | None) -> str | None:
    """A confirmed statewide market is never a city named 'All Of'."""
    text = normalized(market_text(value)).strip(" .!?")
    # A confirmation can be embedded in the initial request, before other filters.
    match = re.search(r"\b(" + "|".join(sorted(US_REGIONS, key=len, reverse=True))
                      + r")\s+statewide(?=\s*(?:[,;.!?]|$))", text)
    if match:
        return US_REGIONS[match[1]]
    if re.fullmatch(
        r"(?:(?:i want|please|search|cover|use|include|across|in) )*"
        r"(?:statewide|(?:the )?(?:whole|entire) state)(?: instead| please)?", text
    ):
        return inherited
    return None


def market_boundary(location: str, country: str) -> dict[str, str | None]:
    """Freeze the verified jurisdiction independently of the mutable query cursor."""
    parts = [normalized(p) for p in location.split(",") if p.strip()]
    regions = US_REGIONS if country == "us" else {}
    state = next((regions[p] for p in reversed(parts) if p in regions), None)
    city = parts[0] if parts and not (len(parts) == 1 and state) else None
    return {"country": country, "state": state, "city": city}
