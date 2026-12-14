import re
import unicodedata
from bisect import bisect_right
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from .contracts import Extraction, HiringRequest, Posting, SkillMention, WorkMode
from .geography import COUNTRIES, US_REGIONS
from .india import CITIES, CITY_NAMES, GROUPS, METROS

CITY_ALIASES = {
    city.casefold(): tuple(name for name, canonical in CITY_NAMES.items() if canonical == city)
    for city in (*CITIES, *METROS)
}

SKILL_ALIASES = {
    "FinOps": ("finops", "cloud cost optimization", "cloud cost optimisation", "cloud cost control"),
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
for group in GROUPS.values():
    for role in group:
        for skill in role.skills:
            SKILL_ALIASES.setdefault(skill, (skill.casefold(),))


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


_SKILL_NAMES = {
    normalized(alias): skill for skill, aliases in SKILL_ALIASES.items() for alias in (skill, *aliases)
}


def canonical_skill(value: str) -> str:
    cleaned = normalized(value)
    return _SKILL_NAMES.get(cleaned, cleaned)


def _skill_pattern(alias: str) -> str:
    # An extension like React.js is evidence for React. Its suffix alone is ambiguous.
    left = r"(?<![\w+#.])" if alias in {"js", "ts"} else r"(?<![\w+#])"
    return left + re.escape(alias) + r"(?![\w+#])"


_SKILL_PATTERNS = [
    (skill, re.compile(_skill_pattern(alias)))
    for skill, aliases in SKILL_ALIASES.items() for alias in aliases
]


def pre_extract_skills(description: str, title: str = "") -> list[SkillMention]:
    original = normalized(description)
    source = _resolve_contrast(original)
    matches = [
        (match.start(), match.end(), skill, match.group(0))
        for skill, pattern in _SKILL_PATTERNS
        for match in pattern.finditer(source)
    ]
    clauses = _requirement_contexts(source, title)
    boundaries, ends = [0], []
    for boundary in _SKILL_BOUNDARY.finditer(source):
        boundaries.append(boundary.end())
        ends.append(boundary.start())
    ends.append(len(source))
    occupied: set[int] = set()
    seen: dict[str, SkillMention] = {}
    for start, end, skill, quote in sorted(
        matches, key=lambda row: (-(row[1] - row[0]), row[0], row[2]),
    ):
        positions = set(range(start, end))
        if occupied.intersection(positions):
            continue
        occupied.update(positions)
        mention = SkillMention(label=skill, quote=quote)
        # Only promote an exact, bounded clause containing this occurrence.
        index = bisect_right(boundaries, start) - 1
        clause = source[boundaries[index]:ends[index]].strip(" ,")
        if (0 < len(clause) <= 200 and not _NEGATED_REQUIREMENT.search(clause)
                and any(context.permits(clause, skill) for context in clauses)):
            cues = [key for key, pattern in _SKILL_REQUIREMENT.items() if pattern.search(clause)]
            if len(cues) == 1 and _direct_request(clause, quote, cues[0]):
                mention = SkillMention(label=skill, quote=original[boundaries[index]:ends[index]].strip(" ,"),
                                       requirement=cues[0])
        if skill not in seen or SKILL_STRENGTH[mention.requirement] > SKILL_STRENGTH[seen[skill].requirement]:
            seen[skill] = mention
    return list(seen.values())


def _grounded_skill(source: str, quote: str, aliases: tuple[str, ...]) -> bool:
    spans = [(match.start(), match.end()) for alias in aliases
             for match in re.finditer(_skill_pattern(alias), source)]
    return any(
        match.start() <= start and end <= match.end()
        for match in re.finditer(re.escape(quote), source)
        for start, end in spans
    )


def _resolve_contrast(text: str) -> str:
    """Preserve quote offsets when the same subject is optional but explicitly preferred."""
    return re.sub(
        r"\b(?:is |are )?(?:optional|not (?:mandatory|required|essential|necessary|a must))(?:\s*,?\s*(?:but|yet|although|though)|\. it)\s+"
        r"(?=(?:(?:is|are|still|would be|highly|strongly) )*(?:preferred|desirable|desired|nice[ -]to[ -]have|a plus|a bonus|beneficial)\b)",
        lambda m: " " * len(m[0]), text,
    )


SKILL_STRENGTH = {"mentioned": 0, "preferred": 1, "required": 2}
_SKILL_REQUIREMENT = {
    "preferred": re.compile(r"\b(?:prefer(?:red)?|preferable|desirable|desired|should have|advantageous|an advantage|a benefit|a bonus|beneficial|nice[ -]to[ -]have|a plus)\b"),
    "required": re.compile(r"\b(?:we need|you (?:will )?need|compulsory|requires?|required|a requirement|a prerequisite|requirements?(?=\s*:)|must|essential|mandatory|necessary|needed)\b"),
}
_NEGATED_REQUIREMENT = re.compile(
    r"\b(?:not compulsory|not preferred|not essential|not mandatory|not a must|not needed|not a plus|not desirable|not advantageous|not beneficial|not an advantage|not a bonus|not a benefit)\b"
    r"|\b(?:not|never)\s+(?:(?:an?|strictly|necessarily|explicitly)\s+)*"
    r"(?:required|a requirement|requirement|necessary|needed|essential|mandatory|compulsory)\b"
    r"|\b(?:no|without)\b[^.;!?]{0,70}\b(?:experience|knowledge|proficiency|requirement|needed|required)\b"
    r"|\b(?:not|never)\s+(?:for\s+)?(?:the |our )?(?:applicants?|candidates?|new hires?|you)\b"
    r"|\b(?:optional|unused|unnecessary|not used|no need for)\b"
    r"|\b(?:for (?:an? |the |our )?(?:other|another|different|separate|previous|former) (?:teams?|roles?|jobs?|positions?|openings?|vacanc(?:y|ies))|"
    r"not (?:this|your|the current) (?:role|job|position)|no longer (?:needed|required|mandatory))\b"
    r"|\b(?:was|were|previously|formerly|used to be|will be|may be|might be|could be) "
    r"(?:(?:a|an|once|previously|formerly|only|soon) )?(?:required|mandatory|compulsory|essential|preferred|needed|necessary|must)\b"
    r"|\b(?:(?:only )?(?:after|upon) (?:a |your )?(?:promotion|probation|onboarding|training)|"
    r"only (?:needed |required )?for (?:internal|external) (?:hires|transfers|applicants)|"
    r"in (?:our |the )?(?:previous|old|former) (?:stack|role|team)|in (?:the )?future|"
    r"(?:required|needed|mandatory|essential) (?:only )?(?:if|when|unless|once))\b"
    r"|\b(?:only if|if assigned|if promoted|if applying|unless assigned|depending on the role)\b"
    r"|\b(?:not (?:for|in) (?:this|the current|your) (?:role|job|position)|"
    r"only (?:needed |required )?for (?:the |our )?(?:team leads?|managers?|other roles?|another team)|"
    r"for (?:the |our )?(?:team leads?|managers?|other roles?) only)\b"
    r"|\b(?:does not|do not|doesn't|don't|never|won't|will not)\s+(?:use|need|require)\b",
)
_COMPLETED_CUE = re.compile(
    r"(\b(?:required|needed|necessary|essential|mandatory|compulsory|preferred|desirable|optional|a plus)\b)"
    r"\s*(?:,|\band\b)(?!\s*(?:not (?:for|the candidate|the applicant|you)|only for))",
)
_SKILL_CLAUSE_BREAK = re.compile(r"[;!?]|\.(?=\s|$)|\b(?:but|whereas|however)\b")


_SKILL_BOUNDARY = re.compile(
    _SKILL_CLAUSE_BREAK.pattern + r"|(?:(?<=required)|(?<=preferred))(?:,| and )(?!\s*(?:not for|only for))"
    r"|(?<=optional),|(?<=essential),|(?<=mandatory),"
)


_ROLE_DENIAL = re.compile(
    r"^\s*[,;.!?]?\s*(?:but |however,? )?(?:(?:this|your|the current) (?:job|position|role) "
    r"(?:does not|doesn't|will not|won't)(?=\s*(?:$|require it\b|need it\b))|not (?:for )?(?:this|your|the current) (?:job|role|position))\b"
)


_OTHER_OWNER = re.compile(
    r"\b(?:for|by|of|among)\s+(?:a |the |our |their )?(?:clients?|customers?|vendors?|"
    r"partners?|stakeholders?|contractors?|(?:[a-z]+ ){0,2}teams?(?! (?:tasks?|projects?|work|activities|meetings?)\b)|managers?|supervisors?)\b"
    r"|\b(?:partners?|clients?|customers?|vendors?|teams?|managers?)\s+(?:requires?|needs?|"
    r"must (?:have|know|use)|(?:are|is) (?:required|expected) to)\b"
)
_RESTRICTED_LEVEL = re.compile(
    r"\b(?:for|of|among)\s+(?:the |our |a )?"
    r"(?P<level>senior|junior|lead|staff|principal|entry[ -]level)s?"
    r"(?:[ -]level)?(?: (?:roles?|positions?|hires?|staff|candidates?|applicants?|engineers?|analysts?))?\b"
)
_EXCLUDED_SUBJECT = re.compile(
    r"^\s*(?:not |except )(?:for )?(?:the |our )?(?:candidate|applicant|new hire|you|this position|this role)\b"
)


_DIFFERENT_VACANCY = re.compile(
    r"\b(?:to|for|on|in) (?:our |the |an? )?(?:other|different|separate|another) "
    r"(?:team|opening|position|vacancy|role|job)s?\b"
)
_FOLLOWING_EXCEPTION = re.compile(
    r"^(?:this|that|it|these|those)(?: (?:requirement|rule|condition)s?)? "
    r"(?:(?:does|do) not apply to|(?:doesn't|don't) apply to|only (?:applies|apply) to|"
    r"(?:applies|apply) (?:only to|to .{1,60} only)|(?:is|are) only for)\b"
)


_LEVEL_EXCEPTION = re.compile(
    r"\b(?P<prefix>except (?:for )?|excluding |not for |waived for |not needed (?:by|for) )?"
    r"(?P<level>senior|junior|lead|staff|principal|entry[ -]level)s?\b"
    r"(?:[ -]level)?(?: (?:roles?|positions?|hires?|staff|candidates?|applicants?|engineers?|analysts?))?"
    r"(?P<exempt> (?:are |is )?(?:exempt|excluded|excepted|need not apply))?"
)


def _level_exception(clause: str, title: str) -> bool:
    """A waiver overrides a general rule. Unknown job level cannot resolve a waiver."""
    levels = {"jr": "junior", "sr": "senior", "entry level": "junior", "entry-level": "junior"}
    role = re.search(r"\b(?:senior|junior|sr|jr|lead|staff|principal|entry[ -]level)\b", normalized(title))
    for qualifier in _LEVEL_EXCEPTION.finditer(clause):
        if not (qualifier["prefix"] or qualifier["exempt"]):
            continue
        if not role or levels.get(role[0], role[0]) == levels.get(qualifier["level"], qualifier["level"]):
            return True
    return False


def _applies_to_vacancy(clause: str, title: str) -> bool:
    """A qualification belonging to someone else is still a mention, never a recruiting criterion."""
    if _DIFFERENT_VACANCY.search(clause) or _level_exception(clause, title):
        return False
    owner = _OTHER_OWNER.search(clause)
    if owner is not None:
        denied = re.search(r"\bnot\s+$", clause[:owner.start()])
        explicit = re.search(r"\bfor (?:this (?:role|position|job)|applicants?|candidates?)\b", clause)
        if not denied and not (owner[0].startswith("by ") and explicit):
            return False
    for level in _RESTRICTED_LEVEL.finditer(clause):
        if not clause[:level.start()].endswith(("except ", "not ")) and not contains(title, level["level"]):
            return False
    return True


@dataclass(frozen=True)
class _Requirement:
    text: str
    excluded: frozenset[str]

    def permits(self, phrase: str, label: str) -> bool:
        return phrase in self.text and label not in self.excluded


_WAIVER = re.compile(
    r"^(?:it|this|that|these|those)(?: (?:skill|condition|requirement)s?)? "
    r"(?:is |are )?(?:no longer |not )(?:required|needed|mandatory|necessary|essential)\b"
)
_CHOICE_LINK = re.compile(r"\s*,?\s+or\s+(?:else\s+)?")
_NAMED_WAIVER = re.compile(r"\b(?:exempt from|do not need|don't need|need not know) (.+)$")


def _choice_groups(clause: str) -> list[dict[str, str]]:
    """Only join neighboring skill spans. An OR between places does not qualify."""
    if " or " not in clause:
        return []
    spans = sorted(
        (m.start(), -m.end(), label, m[0])
        for label, pattern in _SKILL_PATTERNS for m in pattern.finditer(clause)
    )
    groups: list[dict[str, str]] = []
    previous = None
    linked = False
    for start, negative_end, label, alias in spans:
        if previous and start < previous[0]:
            continue
        if previous and _CHOICE_LINK.fullmatch(clause[previous[0]:start]):
            if not linked:
                groups.append({previous[1]: previous[2]})
            groups[-1][label] = alias
            linked = True
        else:
            linked = False
        previous = (-negative_end, label, alias)
    return [g for g in groups if len(g) > 1]


def _requirement_contexts(
    source: str, title: str = "", *, alternatives: set[tuple[str, ...]] | None = None,
) -> list[_Requirement]:
    """Resolve the owner and adjacent denial before checking local or model-supplied quotes."""
    # A comma followed by "but" may create an empty fragment. Look ahead
    # to the next actual phrase before treating a requirement as unconditional.
    clauses = [part.strip() for part in _SKILL_CLAUSE_BREAK.split(_COMPLETED_CUE.sub(r"\1;", source))
               if part.strip(" ,")]
    verified = []
    for index, clause in enumerate(clauses):
        if _NEGATED_REQUIREMENT.search(clause) or not _applies_to_vacancy(clause, title):
            continue
        following = clauses[index + 1] if index + 1 < len(clauses) else ""
        excluded: set[str] = set()
        if _level_exception(following, title):
            named = _NAMED_WAIVER.search(following)
            if not named:
                continue
            excluded.update(label for label, pattern in _SKILL_PATTERNS if pattern.search(named[1]))
            if not excluded:
                continue
        if _WAIVER.match(following) and _applies_to_vacancy(following, title):
            continue
        if any(rule.match(following) for rule in (_ROLE_DENIAL, _EXCLUDED_SUBJECT, _FOLLOWING_EXCEPTION)):
            continue
        exception = re.match(r"^(?:only |except |not for |unless |if |when |(?:candidates|applicants) can apply without)", following)
        if exception and (re.search(r"\b(?:if|when|unless|without it|not for (?:this|the current|your))\b", following)
                          or not _applies_to_vacancy(following, title)):
            continue
        for options in _choice_groups(clause):
            if alternatives is not None and not excluded.intersection(options) and any(
                all(_direct_request(clause, alias, kind) for alias in options.values())
                for kind in _SKILL_REQUIREMENT
            ):
                alternatives.add(tuple(sorted(options)))
            excluded.update(options)
        verified.append(_Requirement(clause, frozenset(excluded)))
    return verified


def skill_choices(posting: Posting) -> set[tuple[str, ...]]:
    source = normalized(posting.description)
    choices: set[tuple[str, ...]] = set()
    if " or " in source:
        _requirement_contexts(_resolve_contrast(source), posting.title, alternatives=choices)
    return choices


def _direct_request(clause: str, alias: str, requirement: str) -> bool:
    """Recognize direct cues and compact skill lists, avoiding unrelated job conditions."""
    for span in re.finditer(_skill_pattern(alias), clause):
        for cue in _SKILL_REQUIREMENT[requirement].finditer(clause):
            before = cue.end() <= span.start()
            gap = clause[cue.end():span.start()] if before else clause[span.end():cue.start()]
            if not before and cue[0] == "must" and not re.search(r"\ba\s+$", gap):
                continue
            if not before and cue[0] in {"require", "requires", "should have"}:
                continue
            if before and cue[0] == "must" and not re.match(r"\s+(?:have|know|use|be proficient|be comfortable)", gap):
                continue
            gap = re.sub(r"\b(?:at least |minimum of |over )?(?:\d{1,2}(?:\s*[-+]\s*\d{0,2})?|"
                         r"one|two|three|four|five|six|seven|eight|nine|ten)\s*(?:years?|yrs?|months?)\b'?", " ", gap)
            gap = re.sub(r"\b(?:candidates?|applicants?)\s+(?=with|who have|having)", " ", gap)
            gap = re.sub(r"\b(?:is|are|be|a|an|both|either|qualifications?|include|includes|comfortable|highly|strongly|still|strong|have|know|use|using|skills?|with|in|of|knowledge|"
                         r"experience|proficient|proficiency|and|or|expertise|working|prior|professional|"
                         r"would|will|considered|seen as|who have|having)\b", " ", gap)
            if all(not item.strip() or canonical_skill(item.strip()) in SKILL_ALIASES
                   for item in re.split(r"[,/:&]|\s{2,}", gap)):
                return True
    return False


def _verified_requirement(skill: SkillMention, quote: str, contexts: list[_Requirement]) -> SkillMention:
    cue = _SKILL_REQUIREMENT.get(skill.requirement)
    quote = _resolve_contrast(quote.rstrip(" .!?;,"))
    aliases = SKILL_ALIASES.get(skill.label, (skill.label,))
    # A single model quote can span multiple requirements. Verify the shared
    # phrase against the enclosing source clause so a shorter quote cannot hide a denial.
    phrases = _SKILL_CLAUSE_BREAK.split(_COMPLETED_CUE.sub(r"\1;", quote))
    if cue is not None and not any(
        cue.search(phrase) and _grounded_skill(context.text, phrase, aliases)
        and any(_direct_request(phrase, alias, skill.requirement) for alias in aliases)
        and not _NEGATED_REQUIREMENT.search(context.text)
        for phrase in map(str.strip, phrases) if phrase
        for context in contexts if context.permits(phrase, skill.label)
    ):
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


def _location_rejection(request: HiringRequest, posting: Posting) -> str | None:
    countries = COUNTRIES.get(request.country, {request.country})
    parts = [normalized(p) for p in request.location.split(",") if p.strip()]
    required = [p for p in parts if p not in countries]
    area = [normalized(part) for part in posting.location_area if part]
    fields = {normalized(p) for value in posting.locations for p in value.split(",") if p.strip()}
    fields.update(area)
    if not fields or not parts:
        return "location_unverified"
    if area and any(area[0] in names for names in COUNTRIES.values()) and area[0] not in countries:
        return "location_mismatch"
    if (len(area) >= 3 and request.country == "us" and area[1] in US_REGIONS
            and any(US_REGIONS.get(part, US_REGIONS[area[1]]) != US_REGIONS[area[1]]
               for label in posting.locations for part in map(normalized, label.split(",")[1:]))):
        return "location_mismatch"
    if not required:
        return None if fields & countries else "location_unverified"
    if request.country == "in" and (target := CITY_NAMES.get(required[0])):
        allowed = set(METROS.get(target, (target,)))
        # The first display component or narrowest provider area is the city.
        # A later state called Delhi cannot establish Delhi city.
        ordered = area[::-1] if area else [
            normalized(part) for loc in posting.locations for part in loc.split(",")
        ]
        city = next((CITY_NAMES[p] for p in ordered if p in CITY_NAMES), None)
        if not city:
            return "location_unverified"
        if city not in allowed or (area and area[-1] not in CITY_NAMES):
            return "location_mismatch"
        state = normalized(CITIES[city])
        named_states = fields & {normalized(s) for s in CITIES.values()}
        if named_states - {state} or any(part != state for part in required[1:]):
            return "location_mismatch"
        return None
    regions = US_REGIONS if request.country == "us" else {}
    qualifiers = {regions.get(field, field) for field in fields}
    if regions:
        # A city display label cannot override a conflicting provider hierarchy.
        target = next((regions[x] for x in reversed(required) if x in regions), None)
        if target and len(area) >= 2 and area[1] in regions and regions[area[1]] != target:
            return "location_mismatch"
        if target and len(required) > 1 and any(
            regions[x] != target for x in fields if x in regions and x != required[0]
        ):
            return "location_mismatch"
    if len(required) == 1 and required[0] in regions:
        return None if regions[required[0]] in qualifiers else "location_mismatch"
    # Adzuna's area runs from broad to narrow. A county name cannot prove a city.
    aliases = set(location_aliases(required[0]))
    if area and area[-1] not in aliases:
        return "location_unverified" if area[-1] in regions or area[-1] in countries else "location_mismatch"
    if not aliases.intersection(fields):
        return "location_mismatch"
    for part in required[1:]:
        if regions.get(part, part) not in qualifiers:
            return "location_mismatch" if part in regions and fields & regions.keys() else "location_unverified"
    return None


_MODE_TERMS: dict[WorkMode, str] = {
    "remote": r"remote",
    "onsite": r"(?:on[ -]?site|in[ -]office|in[ -]person|office[ -]based)",
    "hybrid": r"hybrid",
}
_MODE_CUES = {
    "remote": re.compile(
        r"\b(?:(?:fully|100%)\s+(?:remote|work from home)|remote[- ]only"
        r"|home[ -]based (?:job|position|role)|work from home with no (?:mandatory )?office attendance"
        r"|remote\s+(?:job|position|role)|(?:work from home|work remotely)\s+only)\b",
    ),
    "onsite": re.compile(
        rf"\b(?:(?:fully|100%)\s+{_MODE_TERMS['onsite']}|{_MODE_TERMS['onsite']}\s+(?:only|job|position|role)"
        r"|work(?:ing)?\s+(?:at|from)\s+(?:the|our|an?)\s+[^.!?;]{0,35}\boffice"
        r"|(?:position|role|work)\s+(?:is|will be)\s+(?:on[ -]?site|in[ -]person|office[ -]based))\b",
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
_REQUIRED_ATTENDANCE = re.compile(
    r"\b(?:must|required to|expected to)\s+attend (?:the |our )?office\b"
    r"|\b(?<!no )(?:office attendance|office visits?|in[ -]person meetings?|trips? to (?:the |our )?office) "
    r"(?:(?:are|is) )?(?:required|mandatory|compulsory)\b"
    r"|\b(?:mandatory|required|compulsory) (?:occasional |regular |monthly |quarterly )?"
    r"(?:office visits?|office attendance|in[ -]person meetings?)\b"
    r"|\b(?:must|required to|expected to)\s+(?:work|be|come|report)\s+"
    r"(?:on[ -]?site|(?:in|to|at) (?:the |our )?office)\b"
    r"|\b(?:on[ -]?site|in (?:the )?office)\s+(?:for )?(?:[1-7]|one|two|three|four|five) days?\b"
    r"|\b(?:[1-7]|one|two|three|four|five) days?\s+(?:(?:a|per|each|every) (?:week|month|quarter) )?"
    r"(?:on[ -]?site|in (?:the )?office)\b(?! (?:are |is )?(?:optional|not required))"
)
_TEMPORARY_REMOTE = re.compile(
    r"\b(?:remote(?: work)?|work from home)\b[^.;!?]{0,50}\b(?:(?:only )?(?:during|until|through)|only for|temporar(?:y|ily))\b"
    r"|\b(?:temporary|temporarily) remote\b"
)


_RESIDENCY = re.compile(
    r"\b(?:(?:must|need to|required to|have to|should) (?:currently )?"
    r"(?:(?:live|reside|be(?: physically)?(?: based| located| resident| living)?) (?:in|within)|work from(?! home\b))|"
    r"(?:only (?:open |available )?to |(?:eligible|open|available) only (?:to|for) )?"
    r"residents? of|residency (?:is )?required in|"
    r"(?:candidates|applicants|hires) (?:must be )?(?:based|located|living|residing) in|"
    r"only (?:candidates|applicants) (?:(?:living|residing|located|based) )?in)\s+(?:the )?([^.;!?\n]{1,90})"
    r"|\b(?:only )?([a-z][a-z -]{0,45}?) residents? (?:only|are eligible|may apply)\b"
)
_RESIDENCY_EXCLUSION = re.compile(
    r"\b(?:(?:cannot|can't|may not|must not|do not|don't|unable to) (?:be performed|work|hire(?: candidates| applicants)?|reside|live|be based) (?:in|from)|"
    r"(?:not (?:available|open|permitted|hiring|employing)|unavailable) "
    r"(?:to residents of|to (?:applicants|candidates) (?:in|from)|in|to|for)|"
    r"(?:excluding|other than|except(?: for)?)(?: residents of| (?:applicants|candidates) (?:in|from))?) "
    r"(?:the )?([^.;!?]{1,90})"
)


def _residence_matches(place: str, scope: HiringRequest) -> bool:
    """Alternatives permit any match. A locality and its state must both agree."""
    allowed = {normalized(p) for p in scope.location.split(",")}
    allowed.update(COUNTRIES.get(scope.country, {scope.country}))
    regions = US_REGIONS if scope.country == "us" else {}
    allowed.update(regions.get(p, p) for p in tuple(allowed))
    if scope.country == "in" and (city := CITY_NAMES.get(normalized(scope.location))):
        allowed.add(normalized(CITIES[city]))
    place = re.sub(r"\b(?:the )?state of ", "", place)
    place = re.sub(r"\s+to (?:be considered|apply|qualify|be eligible)$", "", place.strip())
    # A list of states is a union. City, state is a single qualified location.
    for alternative in re.split(r"\s+(?:or|and)\s+|\s*/\s*", place):
        alternative = re.sub(r"^(?:only |for |open to |eligible |restricted to |either |the )+", "", alternative.strip())
        alternative = re.sub(r"\s+(?:only|are eligible|may apply|to (?:qualify|apply|be eligible)|at the time of application)$",
                             "", alternative)
        if regions and "," not in alternative:
            city, _, state = alternative.rpartition(" ")
            if city and len(state) == 2 and state in regions and alternative not in regions:
                alternative = f"{city}, {state}"
        fields = [part.strip().removesuffix(" state") for part in alternative.split(",") if part.strip()]
        if len(fields) > 1 and all(p in regions for p in fields):
            if any(regions[p] in allowed for p in fields):
                return True
            continue
        if fields and all(regions.get(p, p) in allowed or set(location_aliases(p)) & allowed for p in fields):
            return True
    return False


_SUBJECT_PLACE = r"([a-z][a-z' -]{0,45}?)"
_RESIDENT_REQUIRED = re.compile(
    r"\b(?:must be (?:a |an )?|(?:open|available) only to |only open to |only )"
    + _SUBJECT_PLACE + r"(?: residents?\b|[- ]based (?:applicants|candidates)\b)"
)
_RESIDENT_DENIED = re.compile(
    r"\b(?:candidates in |applicants in |residents of )?" + _SUBJECT_PLACE
    + r"(?: residents?|[- ]based (?:applicants|candidates))? "
    r"(?:are |is )?(?:not eligible|ineligible|excluded|cannot apply|may not apply)\b"
)


def _residency_conflict(source: str, scope: HiringRequest) -> bool:
    """Separate denials before reading positive requirements in the same sentence."""
    for clause in re.split(r"[.!?;]|\bbut\b", source):
        exclusions = set(_RESIDENCY_EXCLUSION.findall(clause) + _RESIDENT_DENIED.findall(clause))
        for place in exclusions:
            place = re.sub(r"\s+(?:residents?|candidates?|applicants?)$", "", place.strip())
            if _residence_matches(place, scope):
                return True
        positive = _RESIDENT_DENIED.sub("", _RESIDENCY_EXCLUSION.sub("", clause)).strip()
        required = {a or b for a, b in _RESIDENCY.findall(positive)}
        required.update(_RESIDENT_REQUIRED.findall(positive))
        required.update(_REMOTE_REGION_ONLY.findall(positive))
        if any(not _residence_matches(place, scope) for place in required):
            return True
    return False


def _work_mode_rejection(posting: Posting, scope: HiringRequest, mode: WorkMode) -> str | None:
    title = normalized(posting.title)
    description = normalized(posting.description)
    if mode == "remote" and (_REQUIRED_ATTENDANCE.search(description) or _TEMPORARY_REMOTE.search(description)):
        return "work_mode_unverified"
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
        if scope.country == "in" and normalized(scope.location) == "india":
            wide = re.search(r"\b(?:pan[- ]india|india[- ]wide|anywhere (?:in|across) india|"
                             r"across (?:all of )?india|all over india)\b", title + ". " + description)
            if not wide or re.search(r"\b(?:not|except|excluding|residents? only|must (?:live|reside|be based))\b",
                                     title + ". " + description):
                return "work_mode_region_unverified"
        if _residency_conflict(f"{title}. {description}", scope):
            return "work_mode_region_unverified"
    return None


def exclude_reason(posting: Posting, scope: HiringRequest, cutoff: datetime, days: int) -> str | None:
    if reason := _location_rejection(scope, posting):
        return reason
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
            "junior": ("junior", "jr", "jr.", "entry level", "entry-level", "fresher", "new grad", "new graduate"),
            "intern": ("intern", "internship"),
            "lead": ("lead",), "principal": ("principal",), "staff": ("staff",),
            "mid": ("mid", "mid-level", "intermediate"),
        }
        if not any(
            contains(posting.title, level)
            for level in levels.get(normalized(scope.seniority), (scope.seniority,))
        ):
            return "seniority_unverified"
    if scope.work_mode is None and re.search(
        r"\b(?:remote|home[ -]based|work from home)\b", normalized(posting.description + " " + posting.title)
    ):
        source = normalized(posting.title + ". " + posting.description)
        if _residency_conflict(source, scope):
            return "work_mode_region_unverified"
    if scope.work_mode:
        return _work_mode_rejection(posting, scope, scope.work_mode)
    return None


def ground(record: Extraction, posting: Posting, rejected: dict[str, int] | None = None) -> Extraction:
    def reject(reason: str) -> None:
        if rejected is not None:
            rejected[reason] = rejected.get(reason, 0) + 1

    source = normalized(posting.description)
    grounded: dict[str, SkillMention] = {}
    contexts = _requirement_contexts(_resolve_contrast(source), posting.title)
    for skill in record.skills[:25]:
        name = canonical_skill(skill.label)
        quote = normalized(skill.quote)
        if not name or not quote or len(name) > 70 or len(quote) > 200 or quote not in source:
            reject("invalid_skill_or_quote")
            continue
        aliases = SKILL_ALIASES.get(name, (name,))
        if _grounded_skill(source, quote, aliases):
            checked = _verified_requirement(skill.model_copy(update={"label": name}), quote, contexts)
            if checked.requirement != skill.requirement:
                reject("request_not_supported_in_context")
            previous = grounded.get(name)
            if previous is None or SKILL_STRENGTH[checked.requirement] > SKILL_STRENGTH[previous.requirement]:
                grounded[name] = checked
        else:
            reject("skill_missing_from_quote")
    pay = record.pay_quote
    if not pay or len(pay) > 200 or normalized(pay) not in source:
        pay = None
    return record.model_copy(update={"skills": list(grounded.values()), "pay_quote": pay})
