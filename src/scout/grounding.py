import re
import unicodedata
from datetime import UTC, datetime, timedelta

from .contracts import Extraction, HiringRequest, Posting, SkillMention, WorkMode

_COUNTRY_ALIASES = {
    "us": {"us", "usa", "united states", "united states of america"},
    "gb": {"uk", "gb", "united kingdom", "great britain"},
    "in": {"india", "in"},
}

CITY_ALIASES = {
    "bengaluru": ("bengaluru", "bangalore"),
    "mysuru": ("mysuru", "mysore"),
    "mumbai": ("mumbai", "bombay"),
}

SKILL_ALIASES = {
    "SQL": ("sql",),
    "Python": ("python",),
    "Tableau": ("tableau",),
    "Statistics": ("statistics", "statistical analysis"),
    "Data Visualization": ("data visualization", "data visualisation"),
    "Data Modeling": ("data modeling", "data modelling"),
    "PostgreSQL": ("postgresql", "postgres"),
    "React": ("react.js", "reactjs", "react"),
    "JavaScript": ("javascript", "js"),
    "TypeScript": ("typescript", "ts"),
    "C++": ("c++",),
    "C#": ("c#",),
    ".NET": (".net", "dotnet"),
    "Power BI": ("power bi", "powerbi"),
    "Microsoft Excel": ("microsoft excel", "ms excel", "excel"),
    "Kubernetes": ("kubernetes", "k8s"),
    "Amazon Web Services": ("amazon web services", "aws"),
    "AutoCAD": ("autocad",),
    "SolidWorks": ("solidworks", "solid works"),
    "CAD": ("cad", "computer-aided design"),
    "Finite Element Analysis": ("finite element analysis", "fea"),
    "MATLAB": ("matlab",),
    "Git": ("git",),
    "Docker": ("docker",),
}


def normalized(value: str) -> str:
    return " ".join(
        unicodedata.normalize("NFKC", value).casefold().translate(
            str.maketrans({"–": "-", "—": "-", "−": "-", "’": "'"})
        ).split()
    )


def contains(text: str, term: str) -> bool:
    term = normalized(term)
    if not term:
        return False
    return bool(re.search(r"(?<![\w+#])" + re.escape(term) + r"(?![\w+#])", normalized(text)))


def canonical_skill(value: str) -> str:
    cleaned = normalized(value)
    for skill, aliases in SKILL_ALIASES.items():
        if cleaned in aliases or cleaned == normalized(skill):
            return skill
    return cleaned


def _skill_pattern(alias: str) -> str:
    # An extension like React.js is evidence for React. Its suffix alone is ambiguous.
    left = r"(?<![\w+#.])" if alias in {"js", "ts"} else r"(?<![\w+#])"
    return left + re.escape(alias) + r"(?![\w+#])"


def pre_extract_skills(description: str) -> list[SkillMention]:
    source = normalized(description)
    matches = [
        (match.start(), match.end(), skill, match.group(0))
        for skill, aliases in SKILL_ALIASES.items()
        for alias in aliases
        for match in re.finditer(_skill_pattern(alias), source)
    ]
    occupied: set[int] = set()
    seen: dict[str, SkillMention] = {}
    for start, end, skill, quote in sorted(
        matches, key=lambda row: (-(row[1] - row[0]), row[0], row[2]),
    ):
        positions = set(range(start, end))
        if occupied.intersection(positions):
            continue
        occupied.update(positions)
        seen.setdefault(skill, SkillMention(label=skill, quote=quote))
    return list(seen.values())


def _grounded_skill(source: str, quote: str, aliases: tuple[str, ...]) -> bool:
    spans = [(match.start(), match.end()) for alias in aliases
             for match in re.finditer(_skill_pattern(alias), source)]
    return any(
        match.start() <= start and end <= match.end()
        for match in re.finditer(re.escape(quote), source)
        for start, end in spans
    )


SKILL_STRENGTH = {"mentioned": 0, "preferred": 1, "required": 2}
_SKILL_REQUIREMENT = {
    "preferred": re.compile(r"\b(?:prefer(?:red)?|preferable|desirable|nice[ -]to[ -]have|a plus)\b"),
    "required": re.compile(r"\b(?:requires?|required|requirement|must|essential|mandatory)\b"),
}
_NEGATED_REQUIREMENT = re.compile(
    r"\b(?:not|never)\s+(?:(?:an?|strictly|necessarily|explicitly)\s+)*"
    r"(?:required|a requirement|requirement|necessary|needed|essential|mandatory)\b"
    r"|\b(?:no|without)\b[^.;!?]{0,70}\b(?:experience|knowledge|proficiency|requirement|needed|required)\b"
    r"|\boptional\b",
)
_COMPLETED_CUE = re.compile(
    r"(\b(?:required|needed|necessary|essential|mandatory|preferred|desirable|optional|a plus)\b)\s*,",
)
_SKILL_CLAUSE_BREAK = re.compile(r"[;!?]|\.(?=\s|$)|\b(?:but|whereas|however)\b")


def _verified_requirement(skill: SkillMention, quote: str, contexts: list[str]) -> SkillMention:
    cue = _SKILL_REQUIREMENT.get(skill.requirement)
    quote = quote.rstrip(" .!?;,")
    if cue is not None and (not cue.search(quote) or not any(
        quote in context and not _NEGATED_REQUIREMENT.search(context) for context in contexts
    )):
        return skill.model_copy(update={"requirement": "mentioned"})
    return skill


def parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        day = datetime.fromisoformat(value)
    except ValueError:
        return None
    return day.astimezone(UTC) if day.tzinfo else None


def location_aliases(value: str) -> tuple[str, ...]:
    value = normalized(value)
    for aliases in CITY_ALIASES.values():
        if value in aliases:
            return aliases
    return (value,)


def location_matches(request: HiringRequest, posting: Posting) -> bool:
    parts = [p.strip() for p in request.location.split(",") if p.strip()]
    country_aliases = _COUNTRY_ALIASES.get(request.country, {request.country})
    required = [p for p in parts if normalized(p) not in country_aliases]
    return bool(parts) and all(
        any(contains(loc, alias) for alias in location_aliases(part) for loc in posting.locations)
        for part in required
    )


_MODE_TERMS: dict[WorkMode, str] = {
    "remote": r"remote",
    "onsite": r"(?:on[ -]?site|in[ -]office|office[ -]based)",
    "hybrid": r"hybrid",
}
_MODE_CUES = {
    "remote": re.compile(
        r"\b(?:(?:fully|100%)\s+(?:remote|work from home)|remote[- ]only"
        r"|remote\s+(?:job|position|role)|(?:work from home|work remotely)\s+only)\b",
    ),
    "onsite": re.compile(
        rf"\b(?:(?:fully|100%)\s+{_MODE_TERMS['onsite']}|{_MODE_TERMS['onsite']}\s+(?:only|job|position|role)"
        r"|work(?:ing)?\s+(?:at|from)\s+(?:the|our|an?)\s+[^.!?;]{0,35}\boffice"
        r"|(?:position|role|work)\s+(?:is|will be)\s+(?:on[ -]?site|office[ -]based))\b",
    ),
    "hybrid": re.compile(
        r"\b(?:hybrid\s+(?:job|position|role|schedule|work\b|arrangement|model)"
        r"|(?:position|role|work)\s+(?:is|will be)\s+hybrid)\b",
    ),
}
_MODE_DENIAL = {
    mode: re.compile(
        rf"\b(?:(?:not|no|never|isn't|aren't)\s+(?:(?:an?|fully|entirely|strictly|100%)\s+)*"
        rf"|non[- ]){label}\b"
        rf"|\b{label}\s+(?:(?:work|positions?|roles?|schedules?|options?)\s+)?"
        r"(?:(?:(?:is|are)\s+)?(?:unavailable|prohibited)|"
        r"(?:(?:is|are)\s+not|isn't|aren't|not)\s+(?:available|offered|permitted|allowed|an option))\b",
    )
    for mode, label in _MODE_TERMS.items()
}
_MODE_TITLE_MARKER = {
    mode: re.compile(
        rf"^(?:\s*{label})\b(?!\s+(?:access|cloud|control|desktop|infrastructure|monitoring|sensing)\b)"
        rf"|\b{label}\s*(?:$|[)\]\|])",
    )
    for mode, label in _MODE_TERMS.items()
}
_MODE_CLAUSE_BREAK = re.compile(r"[;!?]|\.(?=\s|$)|\b(?:but|whereas|however)\b")
_REMOTE_REGION_ONLY = re.compile(
    r"\bremote(?:\s+(?:work|position|role|job))?\s+(?:in|within|from)\s+"
    r"(?:the\s+)?([^.!?;]{1,80}?)\s+only\b",
)


def _work_mode_rejection(posting: Posting, scope: HiringRequest, mode: WorkMode) -> str | None:
    title = normalized(posting.title)
    description = normalized(posting.description)
    clauses = [title, *_MODE_CLAUSE_BREAK.split(description)]
    asserted: set[WorkMode] = set()
    denied: set[WorkMode] = set()
    for candidate in _MODE_TERMS:
        for clause in clauses:
            if _MODE_DENIAL[candidate].search(clause):
                denied.add(candidate)
            elif (
                _MODE_CUES[candidate].search(clause)
                or (clause == title and _MODE_TITLE_MARKER[candidate].search(title))
                or (candidate == "remote" and _REMOTE_REGION_ONLY.search(clause))
            ):
                asserted.add(candidate)
    if asserted & denied or len(asserted) > 1:
        return "work_mode_unverified"
    if mode in denied or (asserted and mode not in asserted):
        return "work_mode_mismatch"
    if mode not in asserted:
        return "work_mode_unverified"
    if mode == "remote":
        geography = _COUNTRY_ALIASES.get(scope.country, {scope.country})
        restrictions = _REMOTE_REGION_ONLY.findall(title) + _REMOTE_REGION_ONLY.findall(description)
        if any(not contains(scope.location, place) and place not in geography for place in restrictions):
            return "work_mode_region_unverified"
    return None


def exclude_reason(posting: Posting, scope: HiringRequest, cutoff: datetime, days: int) -> str | None:
    if not location_matches(scope, posting):
        return "location_unverified"
    date = parse_date(posting.posted_at)
    if date and date > cutoff:
        return "future_date"
    if date and date < cutoff - timedelta(days=days):
        return "outside_window"
    if not date and scope.days:
        return "date_unverified"
    if scope.seniority:
        levels = {
            "senior": ("senior", "sr", "sr."),
            "junior": ("junior", "jr", "jr.", "entry level", "entry-level"),
            "lead": ("lead",), "principal": ("principal",), "staff": ("staff",),
            "mid": ("mid", "mid-level", "intermediate"),
        }
        if not any(
            contains(posting.title, level)
            for level in levels.get(normalized(scope.seniority), (scope.seniority,))
        ):
            return "seniority_unverified"
    if scope.work_mode:
        return _work_mode_rejection(posting, scope, scope.work_mode)
    return None


def ground(record: Extraction, posting: Posting) -> Extraction:
    source = normalized(posting.description)
    grounded: dict[str, SkillMention] = {}
    contexts = _SKILL_CLAUSE_BREAK.split(_COMPLETED_CUE.sub(r"\1;", source))
    for skill in record.skills[:25]:
        name = canonical_skill(skill.label)
        quote = normalized(skill.quote)
        if not name or not quote or len(name) > 70 or len(quote) > 200 or quote not in source:
            continue
        aliases = SKILL_ALIASES.get(name, (name,))
        if _grounded_skill(source, quote, aliases):
            checked = _verified_requirement(skill.model_copy(update={"label": name}), quote, contexts)
            previous = grounded.get(name)
            if previous is None or SKILL_STRENGTH[checked.requirement] > SKILL_STRENGTH[previous.requirement]:
                grounded[name] = checked
    pay = record.pay_quote
    if not pay or len(pay) > 200 or normalized(pay) not in source:
        pay = None
    return record.model_copy(update={"skills": list(grounded.values()), "pay_quote": pay})
