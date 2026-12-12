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
    for skill in record.skills[:25]:
        name = canonical_skill(skill.label)
        quote = normalized(skill.quote)
        if not name or not quote or len(name) > 70 or len(quote) > 200 or quote not in source:
            continue
        aliases = SKILL_ALIASES.get(name, (name,))
        if _grounded_skill(source, quote, aliases):
            kind = skill.requirement
            if re.search(r"\b(?:not required|no requirement|not needed)\b", quote):
                kind = "mentioned"
            if kind == "preferred" and not re.search(r"prefer|desirable|nice to have", quote):
                kind = "mentioned"
            if kind == "required" and not re.search(r"requir|must |essential|mandatory", quote):
                kind = "mentioned"
            grounded.setdefault(name, SkillMention(label=name, quote=skill.quote, requirement=kind))
    pay = record.pay_quote
    if not pay or len(pay) > 200 or normalized(pay) not in source:
        pay = None
    return record.model_copy(update={"skills": list(grounded.values()), "pay_quote": pay})
