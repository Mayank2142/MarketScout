import itertools
import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import ValidationError

from .analysis import AnalysisWorkflow
from .config import Limits
from .contracts import CurrencySource, HiringRequest, Intake, ScopeRevision, SearchPlan
from .evidence import EvidenceStore, fingerprint
from .geography import COUNTRIES, US_REGIONS
from .grounding import contains, location_aliases, normalized
from .india import CITIES, CITY_NAMES, CITY_PATTERN, ROLE_PATTERN, ROLES, title_key
from .intent import (
    _CALENDAR,
    _CALENDAR_RETRY,
    _CURRENCY,
    _DAY_RETRY,
    _DAYS,
    _LEVEL_RETRY,
    _MODE,
    _MODE_RETRY,
    _MONEY_RETRY,
    _SENIORITY,
    _explicit_filters,
    _filter_text,
    _unsupported_constraint,
    filter_evidence,
    market_boundary,
    market_text,
    statewide_reply,
)
from .models import ModelCallable, ModelError, ModelResult
from .ports import ProviderError
from .report import ReportWorkflow
from .search import SearchAdapters, SearchWorkflow, propose_search
from .state import ResumeInput, ScoutState

IntakeAdapter = Callable[[dict], ModelResult]
MAX_CLARIFICATIONS = 2
_INTAKE_INVALID = "intake_invalid_schema"
_INTAKE_REPAIR = (
    "The previous response was invalid. Return a valid hiring scope or targeted questions. "
    "A date window must be between 1 and 90 days or null."
)
_OPTIONAL_QUESTION = re.compile(
    r"\b(?:seniority|experience level|currency|remote|hybrid|on[- ]?site|date range|time window)\b",
)
_SCOPE_QUESTION = re.compile(
    r"\b(?:role|title|discipline|specialty|city|location|region|country|state|jurisdiction)\b",
)
_GEOGRAPHY = re.compile(r"\b(?:city|location|region|country|state|jurisdiction)\b", re.IGNORECASE)
_SCOPE_CHANGE = re.compile(r"\b(?:statewide|instead|broaden|widen|across (?:the|all of)|whole state)\b", re.IGNORECASE)
_INDIA_RETRY = (
    "Which single role and Indian market should replace this request? Choose a title and city from "
    "Browse India roles, or search nationwide. Try Product Manager, Pune, India."
)
_INDIA_ROLE = "Which specific role should I search for? Try Software Engineer, Financial Analyst or Product Manager."
_FIXTURE_RETRY = (
    "The local parser supports one role and market, one work arrangement, seniority, currency and 1–90 days. "
    "Which supported request should replace it? Try Senior Data Analyst, Austin, Texas, remote only, past 14 days."
)


@dataclass(frozen=True)
class FetchOutcome:
    status: Literal["ok", "fatal"]
    rows: int = 0
    error_code: str | None = None


SearchBoundary = Callable[[HiringRequest, str], FetchOutcome]


def _place(scope: HiringRequest) -> HiringRequest:
    parts = [part.strip() for part in scope.location.split(",")]
    aliases = CITY_NAMES if scope.country.strip().lower() == "in" else {}
    return scope.model_copy(update={
        "role": scope.role.strip(),
        "location": ", ".join(aliases.get(normalized(p), p) for p in parts if p),
        "country": scope.country.strip().lower(),
    })


def _has_explicit_scope(request: str, scope: HiringRequest) -> bool:
    role, separator, location = request.partition(",")
    given = [normalized(part) for part in location.split(",") if part.strip()]
    resolved = [part.strip() for part in scope.location.split(",") if part.strip()]
    return (
        bool(separator) and len(scope.role.split()) > 1 and normalized(role) == normalized(scope.role)
        and bool(resolved) and len(given) == len(resolved)
        and all(part in location_aliases(place) for part, place in zip(given, resolved, strict=True))
    )


def _country_qualifiers(message: str) -> set[str]:
    text = _filter_text(market_text(message))
    text = re.sub(r"\bu\.s\.(?:a\.)?", "usa", text)
    text = re.sub(r"\bu\.k\.", "uk", text)
    text = text.replace("new mexico", " ")
    text = re.sub(r"\b(?:us|uk) (?:dollars?|pounds?)\b", "", text)
    found = {code for code, names in COUNTRIES.items() for name in names
             if len(name) > 2 and contains(text, name)}
    for part in re.split(r"[,;]", text):
        token = part.strip(" .?!")
        if token in {"uk", "gb", "us"}:
            found.add("gb" if token == "uk" else token)
    if re.search(r"(?<!new )(?<!south )\b(?:england|wales|scotland|northern ireland|gb|uk)\s*(?=[,;.!?]|$)", text):
        found.add("gb")
    if re.search(r"\bUS\s*[.?!]?$", message):
        found.add("us")
    return found


def _explicit_us_state(message: str) -> str | None:
    """Recognize both 'role, city, state' and 'role in city, state'."""
    fields = [normalized(p).strip(" .?!").removesuffix(" statewide")
              for p in re.split(r"[,;]", market_text(message))]
    if len(fields) >= 3 and fields[2] in US_REGIONS:
        return US_REGIONS[fields[2]]
    if (len(fields) >= 2 and fields[1] in US_REGIONS
            and (re.search(r"\b(?:in|near|around|for)\s+.+", fields[0])
                 or fields[1] not in {"new york", "washington"})):
        return US_REGIONS[fields[1]]
    return None


_UNRESOLVED_MARKET = re.compile(
    r"(?:(?:i )?(?:don'?t know|do not know|have no preference|am unsure)|"
    r"not sure|any(?:where| city| location| place)?|whatever|wherever|unsure|no preference|"
    r"you (?:decide|choose|pick)|up to you|doesn'?t matter|not decided|unknown|idk|n/a)"
)


def _vague_market(value: str) -> bool:
    text = normalized(value).strip(" .?!")
    return bool(_UNRESOLVED_MARKET.fullmatch(text) or re.search(
        r"\b(?:i|i'm|no|whatever|whichever|wherever|anywhere|somewhere|any|maybe|unsure|"
        r"does(?:n't| not) matter|don't mind|not sure|you decide|up to you|not decided|"
        r"(?:capital|largest city|biggest city|state capital|city centre|center) of)\b", text
    ))


# Only unambiguous, locally known shorthand may inherit a state from a clarification.
# Other cities remain searchable by giving the full city and state together.
_SHORT_CITY = {
    "texas": {"austin", "dallas", "houston", "fort worth", "san antonio", "el paso", "plano"},
    "washington": {"seattle", "tacoma", "spokane", "bellevue"},
    "california": {"san francisco", "san jose", "los angeles", "san diego", "sacramento"},
    "illinois": {"chicago", "springfield"}, "oregon": {"portland"}, "maine": {"portland"},
    "new york": {"new york", "buffalo"}, "massachusetts": {"boston"},
}


_MARKET_CORRECTION = re.compile(
    r"(?:^|[.,;!?]\s*|\s+)(?:actually[,]? (?:use |choose |search (?:in )?)?|"
    r"(?:sorry|on second thought|on reflection|scratch that)[,: ]+(?:use |choose )?|"
    r"is my last choice[, ]+(?:use|choose|search in) |"
    r"correction[: ,]+|i meant |make (?:that|it) |switch to |change (?:it )?to |use instead )",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class _MarketReply:
    current: str
    superseded: tuple[str, ...]
    rejected: tuple[str, ...]

    @classmethod
    def parse(cls, message: str):
        # Keep the submitted message unchanged in the durable exchange.
        *earlier, current = _MARKET_CORRECTION.split(message.strip())
        city = re.sub(r"^please\s+|[ ,]+please[.!?]*$", "", current, flags=re.IGNORECASE)
        rejected = re.findall(
            r"\b(?:not|except|exclude|excluding|avoid|instead of|rather than|anywhere but|other than)"
            r"\s+(?:in |the )?([^,;.!?]+)", normalized(city)
        )
        return cls(city.strip(" .!?"), tuple(s for s in earlier if s.strip()), tuple(rejected))


def _confirmed_market(reply: str, region: str | None) -> bool:
    if statewide_reply(reply, region):
        return True
    reply = _MarketReply.parse(reply).current
    answer = normalized(market_text(reply)).strip(" .?!")
    # A single clarification can give both the role and the missing city.
    answer = re.sub(r"^(?:in|near|around)\s+", "", ROLE_PATTERN.sub("", title_key(answer)).strip(" ,"))
    if _vague_market(answer):
        return False
    if _country_qualifiers(reply) or (not region and answer in US_REGIONS):
        return True
    if _SCOPE_CHANGE.search(answer):
        return bool(region and re.fullmatch(
            r"(?:search )?(?:statewide|(?:the )?whole state)(?: instead)?", answer
        ))
    fields = [p.strip() for p in answer.split(",")]
    if len(fields) > 1:
        return bool(fields[-2] and fields[-1] in US_REGIONS)
    return answer in CITY_NAMES or bool(region and answer in _SHORT_CITY.get(region, ()))


def _retain_requested_city(request: str, scope: HiringRequest, state: ScoutState) -> HiringRequest:
    """Keep a user-supplied city and state when the model drops one of them."""
    parts = [part.strip() for part in re.split(r"[,;]", request)]
    turns = state.get("exchanges", [])[state.get("scope_exchange_start", 0):]
    if scope.country == "us" and turns and len(parts) >= 2:
        # Accept a city-only model response only when the requester supplied that city.
        named_region = US_REGIONS.get(normalized(parts[1]))
        turn = turns[-1]
        for question in turn["questions"]:
            if (turn.get("fields", {}).get(question["id"]) == "market"
                    or _GEOGRAPHY.search(question["text"])):
                reply = _MarketReply.parse(turn["answers"][question["id"]]).current
                if (named_region and "," not in reply and not _vague_market(reply)
                        and normalized(reply) == normalized(scope.location)
                        and normalized(reply) not in US_REGIONS and not _SCOPE_CHANGE.search(reply)):
                    return scope.model_copy(update={"location": f"{reply}, {named_region.title()}"})
    if scope.country != "us" or len(parts) < 3:
        return scope
    role, city, region = parts[:3]
    if not city or not contains(role, scope.role):
        return scope
    named_state = US_REGIONS.get(normalized(region))
    resolved = normalized(scope.location)
    if not named_state or (US_REGIONS.get(resolved) != named_state and resolved not in location_aliases(city)):
        return scope
    for exchange in turns:
        questions = {question["id"]: question["text"] for question in exchange["questions"]}
        if any(_GEOGRAPHY.search(questions.get(ident, "")) or _SCOPE_CHANGE.search(answer)
               for ident, answer in exchange["answers"].items()):
            return scope
    return scope.model_copy(update={"location": f"{city}, {named_state.title()}"})


def _market_conflict(message: str, scope: HiringRequest) -> bool:
    """Check polarity and unresolved alternatives before trusting the proposed market."""
    reply = _MarketReply.parse(message)
    if reply.superseded:
        # An old city can still occur verbatim in the transcript. Require independent
        # support from the correction itself before allowing any search.
        current = normalized(market_text(reply.current))
        locality = scope.location.split(",")[0]
        if not any(contains(current, name) for name in location_aliases(locality)):
            return True
        message = reply.current
    # OR can be the postal qualifier in Portland OR, including before a national suffix.
    text = normalized(re.sub(r"\bOR(?=\s*(?:[,;.!?]|USA\b|US\b|$))", "Oregon", message))
    if re.search(r"\b(?:or|versus|vs)\s+(?=[a-z0-9])|\bexcept\s+(?:downtown|the city|the metro)\b", text):
        return True
    # A model may choose one of several named markets even though the user
    # has not. Restrict this test to geography, not "SQL and Python" filters.
    if re.search(r"\b(?:neither|nor)\b", text):
        return True
    locality = normalized(scope.location.split(",")[0])
    # Two qualified cities can be written as separate sentences without "or".
    # An explicit correction above has already removed the superseded text.
    for side in re.split(r"\s+and\s+|\s*/\s*|[;.!?]\s+(?=[a-z])", text):
        if side == text or contains(side, locality):
            continue
        if (_explicit_us_state(side) or normalized(side.strip(" ,.")) in CITY_NAMES
                or any(contains(side, city) for city in _SHORT_CITY.get(_explicit_us_state(text), ()))):
            return True
    for part in map(normalized, scope.location.split(",")):
        names = set(location_aliases(part))
        if scope.country == "us" and part in US_REGIONS:
            names.update(k for k, v in US_REGIONS.items() if v == US_REGIONS[part])
        if any(contains(negative, name) for negative in reply.rejected for name in names):
            return True
    return False


def _scope_questions(scope: HiringRequest, request: str, exchanges: list[dict]) -> list[str]:
    """A well-formed model response still needs evidence for its role and market."""
    for index in reversed(range(len(exchanges))):
        turn = exchanges[index]
        if turn.get("questions") and _purpose(turn) == "replace":
            request = " ".join(turn["answers"].values())
            exchanges = exchanges[index + 1:]
            break
    answers = [reply for turn in exchanges for reply in turn["answers"].values()]
    # Resolve only the role alternatives. Geographic choices still need their own answer.
    role_text = title_key(request)
    occupations = list(ROLE_PATTERN.finditer(role_text))
    for left, right in itertools.pairwise(occupations):
        if role_text[left.end():right.start()].strip() not in {"or", "vs", "versus"}:
            continue
        choices = [t["answers"][q["id"]] for t in exchanges for q in t["questions"]
                   if t.get("fields", {}).get(q["id"]) == "role"]
        roles = {ROLES[m[0]] for m in ROLE_PATTERN.finditer(title_key(choices[-1]))} if choices else set()
        if len(roles) != 1 or ROLES.get(title_key(scope.role)) not in roles:
            return [_ROLE_QUESTION]
        request = role_text[:left.start()] + scope.role + role_text[right.end():]
        break
    # A later explicit period replaces just the unsupported calendar expression.
    if any(_purpose(t) == "calendar" for t in exchanges):
        request = _CALENDAR.sub("", normalized(request))
        if not any(_DAYS.search(_filter_text(a)) for a in answers):
            return [_CALENDAR_RETRY]
    text = _filter_text(" ".join([request, *answers]))
    questions = []
    role = normalized(scope.role)
    # A discipline may be supplied separately in a clarification.
    supported_role = contains(text, role) or (answers and all(contains(text, word) for word in role.split()))
    if profile := ROLES.get(title_key(role)):
        supported_role = supported_role or any(
            ROLES[m[0]] == profile for m in ROLE_PATTERN.finditer(title_key(text))
        )
    if not supported_role or role in {"engineer", "analyst", "developer", "manager"}:
        questions.append("Which specific role or discipline should the search cover?")

    countries = COUNTRIES.get(scope.country, {scope.country})
    parts = [normalized(p) for p in scope.location.split(",") if p.strip()]
    places = [p for p in parts if p not in countries]
    if any(_vague_market(p) for p in places):
        questions.append(_MARKET_QUESTION)
    market_messages = [request]
    for turn in reversed(exchanges):
        replies = [turn["answers"][q["id"]] for q in turn["questions"]
                   if turn.get("fields", {}).get(q["id"]) == "market" or _GEOGRAPHY.search(q["text"])]
        if replies:
            market_messages = replies
            if any(not _confirmed_market(a, _explicit_us_state(request)) for a in replies):
                questions.append(_MARKET_FORMAT)
            break
    if any(_market_conflict(message, scope) for message in market_messages):
        return [_MARKET_FORMAT]
    if scope.country == "in":
        named = {CITY_NAMES[m[0]] for m in CITY_PATTERN.finditer(text.replace("delhi-ncr", "delhi ncr"))}
        if named and (not places or named != {CITY_NAMES.get(places[0])}):
            questions.append("Which Indian city or named metro should I use, or should I search all of India?")
    regions = US_REGIONS if scope.country == "us" else {}
    for part in places or parts:
        aliases = location_aliases(part)
        if part in regions:
            aliases = tuple(key for key, value in regions.items() if value == regions[part])
        if not any(contains(text, alias) for alias in aliases):
            questions.append("Which city, state or region should the search cover?")
            break
    region = _explicit_us_state(request)
    statewide = next((state for a in reversed(answers) if (state := statewide_reply(a, region))),
                     statewide_reply(request, None))
    if statewide and (len(places) != 1 or regions.get(places[0]) != statewide):
        questions.append(_MARKET_QUESTION)
    if len(places) == 1 and places[0] in regions and not (
        statewide or _SCOPE_CHANGE.search(text) or any(normalized(a) in regions for a in answers)
    ):
        questions.append("Which city should I use, or should I search statewide?")
    # Check country qualifiers in context so "in" and "us" in ordinary prose are harmless.
    explicit = set()
    for message in [request, *answers]:
        specified = _country_qualifiers(message)
        if specified:
            explicit = specified
            if _explicit_us_state(message):
                explicit = explicit | {"us"}
        elif _explicit_us_state(message):
            explicit = {"us"}
    if explicit and explicit != {scope.country}:
        questions.append("Which country should the search cover?")
    if any(_country_qualifiers(part) - {scope.country} for part in parts if part not in regions):
        questions.append("Which country should the search cover?")
    expected_state = _explicit_us_state(request)
    for reply in answers:
        reply = _MarketReply.parse(reply).current
        tokens = [normalized(part).strip(" .?!") for part in reply.split(",")]
        if updated_state := _explicit_us_state(reply):
            expected_state = updated_state
        elif len(tokens) > 1 and tokens[1] in US_REGIONS:
            expected_state = US_REGIONS[tokens[1]]
        elif _country_qualifiers(reply) - {"us"}:
            expected_state = None
    if expected_state and not any(regions.get(part) == expected_state for part in places):
        questions.append("Which city and state should the search cover?")
    submitted = [normalized(p).strip(" .?!") for p in market_text(request).split(",")]
    # "Role in City (Country)" supplies a locality even with no comma before it.
    # Remove the matched occupation first, including titles like "Engineer in Test".
    title_field = submitted[0].replace(role, "", 1)
    if profile:
        title_field = ROLE_PATTERN.sub(
            lambda m: "" if ROLES[m[0]] == profile else m[0], title_key(title_field)
        )
    city_phrase = re.search(r"\b(?:in|around|near)\s+(.+)$", title_field)
    if (city_phrase and scope.country in {"us", "gb"} and not answers and len(submitted) >= 2
            and (_country_qualifiers(submitted[1]) or submitted[1] in regions)
            and not any(p in location_aliases(city_phrase[1]) for p in places)):
        questions.append(_MARKET_FORMAT)
    if len(submitted) >= 3 and (_country_qualifiers(submitted[2]) or submitted[2] in US_REGIONS):
        city = submitted[1]
        if (city and not any(_SCOPE_CHANGE.search(a) or "," in a for a in answers)
                and city not in US_REGIONS and not any(p in location_aliases(city) for p in places)):
            questions.append("Which city and country should the search cover?")
    if clarification := _unsupported_constraint(text):
        return [clarification]
    if re.search(r"\b(?:remote|hybrid|on[ -]?site)\s+(?:preferred|optional|if possible)\b"
                 r"|\b(?:prefer|preferably)\s+(?:remote|hybrid|on[ -]?site)\b", text):
        questions.append(_FIXTURE_RETRY)
    if re.search(r"\b(?:not|except|without|exclude|excluding|no)\s+(?:fully\s+)?"
                 r"(?:senior|junior|mid|principal|lead|staff)\b", text):
        questions.append(_FIXTURE_RETRY)
    if any(len(set(pattern.findall(_filter_text(message)))) > 1
           for message in [request, *answers] for pattern in (_MODE, _DAYS, _SENIORITY, _CURRENCY)):
        questions.append(_FIXTURE_RETRY)
    return list(dict.fromkeys(questions))[:3]


def _ground_filters(scope: HiringRequest, payload: dict) -> tuple[HiringRequest, dict[str, str], dict[str, str]]:
    """An omitted window remains expandable. Model guesses never override explicit fields."""
    messages = [("request", payload["request"])]
    for turn in payload["exchanges"]:
        if _purpose(turn) == "replace":
            messages.clear()
        messages.extend((q["id"], turn["answers"][q["id"]]) for q in turn["questions"])
    filters = dict.fromkeys(("work_mode", "currency", "seniority", "days"))
    sources = {}
    evidence = {}
    for origin, message in messages:
        text = _filter_text(message)
        update = _explicit_filters(text)
        if re.search(r"\b(?:any|all|no preference for)\s+(?:work |working )?(?:modes?|arrangements?)\b", text):
            update["work_mode"] = None
        if re.search(r"\b(?:any|all)\s+(?:seniority|levels?)\b", text):
            update["seniority"] = None
        filters.update(update)
        sources.update(dict.fromkeys(update, origin))
        for key in update:
            evidence.pop(key, None)
        evidence.update(filter_evidence(message, update))
    return scope.model_copy(update=filters), sources, evidence


_FILTER_NAMES = ("days", "seniority", "currency", "work_mode")


def _constraint_status(scope, questions, messages):
    status = {key: "resolved" if scope and getattr(scope, key) is not None else "absent"
              for key in ("role", "location", "country", *_FILTER_NAMES)}
    if not scope:
        status["role"] = status["location"] = status["country"] = "ambiguous"
        for key, pattern, retry in zip(_FILTER_NAMES, (_DAYS, _SENIORITY, _CURRENCY, _MODE),
                                       (_DAY_RETRY, _LEVEL_RETRY, _MONEY_RETRY, _MODE_RETRY), strict=True):
            hits = [set(pattern.findall(_filter_text(m))) for m in messages]
            if any(len(group) > 1 for group in hits):
                status[key] = "conflicting"
            elif retry in questions or (key == "days" and _CALENDAR_RETRY in questions):
                status[key] = "unsupported"
            elif any(hits):
                status[key] = "ambiguous"
    return status


def build_graph(
    store: EvidenceStore,
    intake_adapter: IntakeAdapter,
    countries: frozenset[str],
    checkpointer,
    *,
    model_budget: int = 30,
    paid_intake: bool = False,
    local_intake: bool = False,
    fetch_page: SearchBoundary | None = None,
    search_adapters: SearchAdapters | None = None,
    analysis_adapter: ModelCallable | None = None,
    local_analysis: bool = False,
    limits: Limits | None = None,
):
    limits = limits or Limits()

    def call_intake(state: ScoutState, payload: dict) -> Intake:
        if local_analysis or local_intake:
            return Intake.model_validate(intake_adapter(payload).payload)
        run_id = state["run_id"]
        operation = f"model:intake:{state.get('clarification_round', 0)}:{fingerprint(payload)}"
        attempts = store.calls(run_id, operation) if paid_intake else []
        repair = False
        for attempt in attempts:
            outcome = attempt["outcome"]
            if outcome is None:
                continue
            receipt = json.loads(attempt["receipt_json"])
            if outcome == "ok":
                return Intake.model_validate(receipt["intake"])
            if receipt["code"] != _INTAKE_INVALID:
                raise ModelError("intake_unavailable")
            repair = True
        for index in range(len(attempts), 2):
            key = f"{operation}:{index}"
            if paid_intake and not store.begin_call(run_id, key, "model", model_budget):
                raise ModelError("model_budget_exhausted")
            arguments = {**payload, "repair_feedback": _INTAKE_REPAIR} if repair else payload
            try:
                model_result = intake_adapter(arguments)
                result = Intake.model_validate(model_result.payload)
            except (ModelError, ValueError) as error:
                repair = isinstance(error, ValidationError) or (
                    isinstance(error, ModelError) and str(error) == "model_schema_invalid"
                )
                if paid_intake:
                    code = _INTAKE_INVALID if repair else "intake_unavailable"
                    store.finish_call(run_id, key, "error", {"code": code})
                if not repair:
                    raise
                continue
            if paid_intake:
                store.finish_call(run_id, key, "ok", {
                    "intake": result.model_dump(mode="json"),
                    "input_tokens": model_result.input_tokens,
                    "output_tokens": model_result.output_tokens,
                })
            return result
        raise ModelError("intake_attempts_exhausted")

    def intake(state: ScoutState) -> dict:
        if state.get("approved_plan") and not state.get("exchanges"):
            # A server-built, explicitly approved city plan needs no second model interpretation.
            plan = SearchPlan.model_validate(state["approved_plan"])
            if plan.scope.country not in countries or plan != propose_search(plan.scope, limits.target):
                return {"stage": "intake", "status": "failed", "error_code": "invalid_search_plan"}
            return {"stage": "intake", "scope": plan.scope.model_dump(mode="json"),
                    "market_boundary": market_boundary(plan.scope.location, plan.scope.country),
                    "constraint_status": _constraint_status(plan.scope, [], []),
                    "filter_sources": {k: "approved plan" for k in ("work_mode", "days", "seniority", "currency")
                                       if getattr(plan.scope, k) is not None},
                    "currency_source": "request", "question_candidates": [], "status": "running"}
        payload = {
            "request": state["raw_request"],
            "exchanges": state.get("exchanges", [])[state.get("scope_exchange_start", 0):],
            "supported_countries": sorted(countries),
        }
        try:
            decision = call_intake(state, payload)
        except (ModelError, ValueError):
            return {"stage": "intake", "status": "failed", "error_code": "intake_unavailable"}

        scope = _place(decision.scope) if decision.scope else None
        proposed = scope
        pending = state.get("pending_scope_revision")
        before = HiringRequest.model_validate(pending["before"]) if pending else None
        edit = pending["edit"] if pending else None
        origins = dict(state.get("filter_sources", {})) if edit else {}
        spans = dict(state.get("filter_evidence", {})) if edit else {}
        if scope is not None:
            scope = _retain_requested_city(state["raw_request"], scope, state)
            if edit is None:
                scope, origins, spans = _ground_filters(scope, payload)
            if edit is not None and before is not None:
                preserved = before.model_dump(exclude={"role", "location", "country"})
                if edit["role"] is None:
                    preserved["role"] = before.role
                if edit["location"] is None:
                    preserved.update(location=before.location, country=before.country)
                scope = scope.model_copy(update=preserved)
        questions = list(dict.fromkeys(q.strip() for q in decision.questions if q.strip()))
        if scope and scope.country not in countries:
            scope = None
            questions = ["Which supported country should the search cover?"]
        if scope and (not scope.role or not scope.location):
            scope = None
        # Ignore optional preferences only when the model's role and geography match the request.
        if scope and questions and _has_explicit_scope(state["raw_request"], scope) and all(
            _OPTIONAL_QUESTION.search(normalized(question))
            and not _SCOPE_QUESTION.search(normalized(question))
            for question in questions
        ):
            questions = []
        if scope and scope.days is not None and not 1 <= scope.days <= 90:
            questions = [_FIXTURE_RETRY]
        if scope and not questions:
            questions = _scope_questions(scope, payload["request"], payload["exchanges"])
        # A complete scope and unresolved questions cannot both authorize retrieval.
        if questions:
            scope = None
        currency_source: CurrencySource | None = None
        if scope is not None:
            requested = (scope.currency or "").strip().upper()
            if pending is not None and edit is not None:
                currency_source = pending["currency_source"]
            elif requested:
                currency_source = "request"
                scope = scope.model_copy(update={"currency": requested})
            elif preferred := state.get("preferred_currency"):
                currency_source = "preference"
                scope = scope.model_copy(update={"currency": preferred})
                origins["currency"] = "preference"
        adjustments = dict(state.get("filter_adjustments", {})) if edit else {}
        if proposed and scope and not local_analysis and not local_intake and paid_intake:
            for name in _FILTER_NAMES:
                if getattr(proposed, name) != getattr(scope, name):
                    adjustments[name] = ("Retained verified value over model proposal"
                                         if getattr(scope, name) is not None else
                                         "Ignored model suggestion without user support")
        updates = {
            "status": "running",
            "stage": "intake",
            "constraint_status": _constraint_status(scope, questions, [
                payload["request"], *(a for turn in payload["exchanges"] for a in turn["answers"].values())
            ]),
            "filter_adjustments": adjustments,
            "scope": scope.model_dump(mode="json") if scope else None,
            "currency_source": currency_source,
            "market_boundary": market_boundary(scope.location, scope.country) if scope else None,
            "filter_sources": origins, "filter_evidence": spans,
            "question_candidates": questions or ([] if scope else [
                "Which role and location should the search cover?"
            ]),
        }
        if scope is not None and before is not None:
            updates["pending_scope_revision"] = None
            if before != scope:
                revision = ScopeRevision(
                    before=before, after=scope, after_clarifications=len(state.get("exchanges", [])),
                )
                updates["scope_revisions"] = [
                    *state.get("scope_revisions", []), revision.model_dump(mode="json"),
                ]
        return updates

    def route_intake(state: ScoutState) -> str:
        if state.get("status") == "failed":
            return "end"
        if state.get("scope") is not None:
            return "prepare_search_plan" if state.get("review_search_plan") else "plan_search"
        return "needs_input" if state.get("clarification_round", 0) >= MAX_CLARIFICATIONS else (
            "prepare_questions"
        )

    def prepare_questions(state: ScoutState) -> dict:
        round_number = state.get("clarification_round", 0) + 1
        questions = [
            {"id": f"r{round_number}-q{i}", "text": question[:500]}
            for i, question in enumerate(state["question_candidates"][:3], 1)
        ]
        fields = {q["id"]: _QUESTION_FIELDS.get(q["text"], "other") for q in questions}
        return {"questions": questions, "question_fields": fields,
                "stage": "prepare_questions", "status": "waiting_input"}

    def clarify_interrupt(state: ScoutState) -> dict:
        # This node replays on resume. Questions are already durable upstream.
        answer = interrupt({"questions": state["questions"]})
        return {"resume_payload": answer, "stage": "clarify_interrupt"}

    def merge_answers(state: ScoutState) -> dict:
        payload = ResumeInput.model_validate(state["resume_payload"])
        if payload.cancel:
            return {"status": "cancelled", "stage": "cancelled", "resume_payload": None}
        return {
            "status": "running",
            "stage": "merge_answers",
            "clarification_round": state.get("clarification_round", 0) + 1,
            "exchanges": [{
                "interrupt_id": payload.interrupt_id,
                "questions": state["questions"],
                "fields": state.get("question_fields", {}),
                "answers": {q["id"]: payload.answers[q["id"]] for q in state["questions"]},
            }],
            "resume_payload": None,
        }

    def needs_input(state: ScoutState) -> dict:
        return {
            "status": "needs_input", "stage": "needs_input",
            "error_code": "scope_unresolved",
        }

    def prepare_search_plan(state: ScoutState) -> dict:
        proposal = propose_search(HiringRequest.model_validate(state["scope"]), limits.target)
        return {
            "proposed_plan": proposal.model_dump(mode="json"), "questions": [],
            "status": "waiting_input", "stage": "prepare_search_plan",
        }

    def search_plan_interrupt(state: ScoutState) -> dict:
        answer = interrupt({"kind": "search_plan", "plan": state["proposed_plan"]})
        return {"resume_payload": answer, "stage": "search_plan_interrupt"}

    def apply_search_plan(state: ScoutState) -> dict:
        payload = ResumeInput.model_validate(state["resume_payload"])
        if payload.cancel:
            return {"status": "cancelled", "stage": "cancelled", "resume_payload": None}
        edit = payload.edited_scope
        if edit is not None or payload.revised_request is not None:
            before = HiringRequest.model_validate(state["proposed_plan"]["scope"])
            request = f"{edit.role or before.role}, {edit.location or before.location}" if edit else payload.revised_request
            return {
                "raw_request": request, "scope": None, "proposed_plan": None,
                "pending_scope_revision": {
                    "before": before.model_dump(mode="json"),
                    "edit": edit.model_dump(mode="json") if edit else None,
                    "currency_source": state.get("currency_source"),
                },
                "scope_exchange_start": len(state.get("exchanges", [])), "clarification_round": 0,
                "status": "running", "stage": "intake", "resume_payload": None,
            }
        assert payload.approved_plan is not None
        return {
            "approved_plan": payload.approved_plan.model_dump(mode="json"), "status": "running",
            "stage": "apply_search_plan", "resume_payload": None,
        }

    def route_plan(state: ScoutState) -> str:
        if state["status"] == "cancelled":
            return "cancelled"
        return "plan_search" if state.get("approved_plan") else "intake"

    def plan_search(state: ScoutState) -> dict:
        plan = state.get("approved_plan")
        if plan is None and search_adapters is not None:
            plan = propose_search(HiringRequest.model_validate(state["scope"]), limits.target).model_dump(mode="json")
        return {
            "status": "ready_to_search", "stage": "plan_search",
            "as_of_utc": store.freeze_cutoff(state["run_id"], approved_plan=plan),
            "search_round": 0, "pending_tool_calls": [], "tool_repair_count": 0,
            "tool_repair_feedback": None, "questions": [], "search_rounds_attempted": [],
        }

    def fetch_first_page(state: ScoutState) -> dict:
        assert fetch_page is not None
        try:
            outcome = fetch_page(HiringRequest.model_validate(state["scope"]), state["as_of_utc"])
        except ProviderError as error:
            outcome = FetchOutcome("fatal", error_code=error.code)
        if outcome.status == "fatal":
            return {"stage": "fetch_page", "provider_fatal": True,
                    "error_code": outcome.error_code or "provider_unavailable"}
        return {"stage": "fetch_page", "provider_fatal": False, "fetched_rows": outcome.rows}

    builder = StateGraph(ScoutState)
    builder.add_node("intake", intake)
    builder.add_node("prepare_questions", prepare_questions)
    builder.add_node("clarify_interrupt", clarify_interrupt)
    builder.add_node("merge_answers", merge_answers)
    builder.add_node("needs_input", needs_input)
    builder.add_node("prepare_search_plan", prepare_search_plan)
    builder.add_node("search_plan_interrupt", search_plan_interrupt)
    builder.add_node("apply_search_plan", apply_search_plan)
    builder.add_node("plan_search", plan_search)
    builder.add_edge(START, "intake")
    builder.add_conditional_edges("intake", route_intake, {
        "prepare_questions": "prepare_questions", "needs_input": "needs_input",
        "prepare_search_plan": "prepare_search_plan", "plan_search": "plan_search", "end": END,
    })
    builder.add_edge("prepare_questions", "clarify_interrupt")
    builder.add_edge("clarify_interrupt", "merge_answers")
    builder.add_conditional_edges(
        "merge_answers", lambda s: "cancelled" if s["status"] == "cancelled" else "continue",
        {"cancelled": END, "continue": "intake"},
    )
    builder.add_edge("needs_input", END)
    builder.add_edge("prepare_search_plan", "search_plan_interrupt")
    builder.add_edge("search_plan_interrupt", "apply_search_plan")
    builder.add_conditional_edges("apply_search_plan", route_plan, {
        "cancelled": END, "plan_search": "plan_search", "intake": "intake",
    })
    if search_adapters is not None:
        search = SearchWorkflow(
            store, search_adapters, limits, review_enabled=analysis_adapter is not None or local_analysis,
        )
        builder.add_node("prepare_search", search.prepare)
        builder.add_node("select_search", search.select)
        builder.add_node("fetch_page", search.fetch)
        builder.add_node("broaden_search", search.broaden)
        builder.add_edge("plan_search", "prepare_search")
        transitions = {
            "select": "select_search", "fetch": "fetch_page",
            "broaden": "broaden_search", "end": END,
        }
        routed = ["prepare_search", "select_search", "fetch_page", "broaden_search"]
        if analysis_adapter is not None or local_analysis:
            review = AnalysisWorkflow(store, analysis_adapter, limits)
            report = ReportWorkflow(store, fixture=not paid_intake)
            builder.add_node("review_postings", review.prepare_wave)
            builder.add_node("review_batch", review.review_batch)
            builder.add_node("merge_review_batches", review.merge_wave)
            builder.add_node("advance_search", search.advance)
            builder.add_node("save_market_brief", report.compose)
            builder.add_conditional_edges(
                "review_postings", review.dispatch_wave, ["review_batch", "advance_search"],
            )
            builder.add_edge("review_batch", "merge_review_batches")
            builder.add_conditional_edges(
                "merge_review_batches",
                lambda state: "review_postings" if state["review_has_more"] else "advance_search",
                ["review_postings", "advance_search"],
            )
            builder.add_edge("save_market_brief", END)
            transitions.update(review="review_postings", compose="save_market_brief")
            routed.append("advance_search")

        def route_search(state: ScoutState) -> str:
            if (
                state["search_route"] == "end" and (analysis_adapter is not None or local_analysis)
                and state["status"] == "ready_for_analysis"
            ):
                return "compose"
            return state["search_route"]

        for node in routed:
            builder.add_conditional_edges(node, route_search, transitions)
    elif fetch_page is None:
        builder.add_edge("plan_search", END)
    else:
        builder.add_node("fetch_page", fetch_first_page)
        builder.add_node("provider_failed", lambda _: {"status": "failed", "stage": "provider_failed"})
        builder.add_node("ready_for_analysis", lambda _: {
            "status": "ready_for_analysis", "stage": "ready_for_analysis",
        })
        builder.add_edge("plan_search", "fetch_page")
        builder.add_conditional_edges(
            "fetch_page", lambda s: "fatal" if s["provider_fatal"] else "ok",
            {"fatal": "provider_failed", "ok": "ready_for_analysis"},
        )
        builder.add_edge("provider_failed", END)
        builder.add_edge("ready_for_analysis", END)
    return builder.compile(checkpointer=checkpointer)


def _india_catalog(text: str) -> ModelResult:
    text = title_key(text)
    cities = {CITY_NAMES[m[0]] for m in CITY_PATTERN.finditer(text)}
    roles = {ROLES[m[0]] for m in ROLE_PATTERN.finditer(text)}
    if len(cities) > 1 or len(roles) > 1:
        return ModelResult({"questions": [_INDIA_RETRY]})
    city = next(iter(cities), None)
    remaining = CITY_PATTERN.sub(" ", ROLE_PATTERN.sub(" ", text))
    if city in CITIES:
        remaining = re.sub(r"\b" + re.escape(CITIES[city].casefold()) + r"\b", " ", remaining)
    filters = _explicit_filters(remaining)
    for pattern in (_MODE, _DAYS, _SENIORITY, _CURRENCY):
        if len(set(pattern.findall(remaining))) > 1:
            return ModelResult({"questions": [_INDIA_RETRY]})
        remaining = pattern.sub(" ", remaining)
    remaining = re.sub(
        r"\b(?:pan india|india wide|all of india|all india|india|in|for|only|the|past|last|previous|currency|"
        r"salary|pay|report|level|fully|hire|hiring|a|an|of|over|with|days|jobs?|roles?|across|find|"
        r"show|me|please|search|looking|we|are|based)\b", " ", remaining,
    )
    if not roles and remaining.strip(" ,;.?!") in {
        "", "developer", "engineer", "analyst", "finance", "product", "manager", "engineering",
    }:
        return ModelResult({"questions": [_INDIA_ROLE]})
    if not roles or re.search(r"\w", remaining) or not 1 <= filters.get("days", 30) <= 90:
        return ModelResult({"questions": [_INDIA_RETRY]})
    scope = HiringRequest(role=next(iter(roles)).title, location=city or "India", country="in", **filters)
    return ModelResult(Intake(scope=scope, questions=[]).model_dump(mode="json"))


_ROLE_QUESTION = "Which role or engineering discipline are you hiring for?"
_MARKET_QUESTION = "Which city or region should the search cover?"
_MARKET_FORMAT = "Which city and US state or UK country should I use? Try Seattle, WA or London, UK."
_QUESTION_FIELDS = {
    _ROLE_QUESTION: "role", _INDIA_ROLE: "india_role",
    _MARKET_QUESTION: "market", _MARKET_FORMAT: "market",
    _INDIA_RETRY: "replace", _FIXTURE_RETRY: "replace",
    _CALENDAR_RETRY: "calendar",
    _MODE_RETRY: "replace", _DAY_RETRY: "replace", _LEVEL_RETRY: "replace", _MONEY_RETRY: "replace",
}


def _purpose(turn: dict) -> str:
    first = turn["questions"][0]
    # Older checkpoints predate field IDs.
    return turn.get("fields", {}).get(first.get("id")) or _QUESTION_FIELDS.get(first["text"], "other")


def _complete_market(previous: str, reply: str) -> str:
    """A city reply fills the missing locality. A new fully qualified market replaces the old one."""
    if statewide := statewide_reply(reply, _explicit_us_state(previous)):
        return f"{statewide} statewide"
    reply = market_text(_MarketReply.parse(reply).current)
    if "," in reply or _country_qualifiers(reply):
        return reply
    fields = [normalized(p).strip(" .?!") for p in previous.split(",")]
    region = next((US_REGIONS[f] for f in fields[1:] if f in US_REGIONS), None)
    if _vague_market(reply):
        return region or reply
    if region and normalized(reply) not in US_REGIONS and not _SCOPE_CHANGE.search(reply):
        return f"{reply}, {region.title()}"
    if len(fields) == 2 and fields[1] not in US_REGIONS and normalized(reply) in US_REGIONS:
        return f"{fields[1]}, {reply}"
    return reply


def catalog_intake(payload: dict) -> ModelResult:
    """Resolve supported role and location phrases without contacting a model."""
    parts = [market_text(payload["request"])]
    for exchange in payload["exchanges"]:
        field = _purpose(exchange)
        answers = [exchange["answers"][q["id"]] for q in exchange["questions"]]
        previous = ", ".join(parts)
        if field == "calendar":
            if not _DAYS.search(_filter_text(answers[0])):
                return ModelResult({"questions": [_CALENDAR_RETRY]})
            parts = [_CALENDAR.sub("", normalized(previous)).strip(" ,"), *answers]
        elif field == "replace":
            parts = answers
        elif field == "role":
            discipline = normalized(answers[0])
            if discipline in {"mechanical", "civil", "software", "electrical"}:
                answers[0] += " Engineer"
            if len(answers) == 1:
                remaining = re.sub(r"\b(?:developer|engineer|analyst|manager)\b", "", previous, flags=re.IGNORECASE)
                parts = [answers[0], remaining]
            else:
                parts = [answers[0], _complete_market(previous, answers[1])]
        elif field == "market":
            parts = [previous.split(",")[0], _complete_market(previous, answers[0])]
        elif field == "india_role":
            parts = [re.sub(r"\b(?:developer|engineer|analyst|finance|product|manager|engineering)\b",
                            "", previous, flags=re.IGNORECASE), *answers]
        else:
            parts.extend(answers)
    text = _filter_text(" ".join(market_text(part) for part in parts))
    if clarification := _unsupported_constraint(text):
        return ModelResult({"questions": [clarification]})
    if CITY_PATTERN.search(text) or re.search(r"\bindia\b", text):
        return _india_catalog(text)
    return _international_catalog(text)


_REGION_PATTERN = "|".join(map(re.escape, sorted(US_REGIONS, key=len, reverse=True)))
_US_MARKET = re.compile(
    rf"^(?P<city>[a-z][a-z .'-]{{0,65}}?),\s*(?P<region>{_REGION_PATTERN})"
    r"(?:,\s*(?:us|usa|united states(?: of america)?))?$"
)
_UK_MARKET = re.compile(r"^([a-z][a-z .'-]{0,65}?),\s*(?:gb|uk|united kingdom|great britain|england|scotland|wales|northern ireland)$")


def _international_catalog(text: str) -> ModelResult:
    """Pair one supported occupation with an independently parsed market."""
    text = re.sub(r"\bprefer(?:red)?\s+[\w -]+?\s+experience\b", "", text)
    filters = _explicit_filters(text)
    if not 1 <= filters.get("days", 30) <= 90:
        return ModelResult({"questions": [_FIXTURE_RETRY]})
    for pattern in (_MODE, _DAYS, _SENIORITY, _CURRENCY):
        if len(set(pattern.findall(text))) > 1:
            return ModelResult({"questions": [_FIXTURE_RETRY]})
        text = pattern.sub(" ", text)
    text = re.sub(r"\b(?:only|the|past|last|previous|currency|salary|pay|report|level|fully|hire|hiring|over|with|days)\b",
                  " ", text)
    roles = {m[0] for m in ROLE_PATTERN.finditer(text)}
    roles.update(re.findall(r"\bregistered nurse\b", text))
    if len(roles) > 1:
        return ModelResult({"questions": [_FIXTURE_RETRY]})
    role = next(iter(roles), None)
    if role:
        text = text.replace(role, " ")
    text = re.sub(r"^\s*(?:engineer|developer|manager|analyst)\b", "", text)
    text = re.sub(r"^\s*(?:in|for)\s+", "", text)
    market = " ".join(text.strip(" ,;.?!").split())
    market = re.sub(r",\s*,+", ",", market).strip(" ,")
    country = location = None
    if market.endswith(" statewide") and market.removesuffix(" statewide") in US_REGIONS:
        city = ""
        location, country = US_REGIONS[market.removesuffix(" statewide")].title(), "us"
    elif match := _US_MARKET.fullmatch(market):
        city, region = match.groups()
        location, country = f"{city.title()}, {US_REGIONS[region].title()}", "us"
    elif match := _UK_MARKET.fullmatch(market):
        city = match[1]
        location, country = city.title(), "gb"
    if location and city and _vague_market(city):
        location = None
    if location and re.search(r"\b(?:or|and|except|not|without|exclude|any|in|for)\b", city):
        return ModelResult({"questions": [_FIXTURE_RETRY]})
    questions = []
    if not role:
        questions.append(_ROLE_QUESTION)
    if not location:
        if role and market and market not in US_REGIONS:
            questions.append(_MARKET_FORMAT)
        else:
            questions.append(_MARKET_QUESTION)
    if questions:
        return ModelResult({"questions": questions})
    title = role.title() if role == "registered nurse" else ROLES[role].title
    scope = HiringRequest(role=title, location=location, country=country, **filters)
    return ModelResult(Intake(scope=scope, questions=[]).model_dump(mode="json"))


fixture_intake = catalog_intake  # Compatibility for the offline test harness.
