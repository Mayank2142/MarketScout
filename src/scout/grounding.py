import re
import unicodedata
from datetime import UTC, datetime, timedelta

from .contracts import Extraction, HiringRequest, Posting, SkillMention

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
    country_aliases = {
        "us": {"us", "usa", "united states"},
        "gb": {"uk", "gb", "united kingdom", "great britain"},
        "in": {"india", "in"},
    }.get(request.country, {request.country})
    required = [p for p in parts if normalized(p) not in country_aliases]
    return bool(parts) and all(
        any(contains(loc, alias) for alias in location_aliases(part) for loc in posting.locations)
        for part in required
    )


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
        phrases = {
            "remote": ("fully remote", "100% remote", "remote position", "work from home"),
            "onsite": ("on-site", "on site", "onsite", "in office"),
            "hybrid": ("hybrid",),
        }[scope.work_mode]
        if not (
            contains(posting.title, scope.work_mode)
            or any(contains(posting.description, phrase) for phrase in phrases)
        ):
            return "work_mode_unverified"
        if scope.work_mode == "remote" and (
            contains(posting.description, "not remote")
            or contains(posting.description, "remote work is not available")
        ):
            return "work_mode_unverified"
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
