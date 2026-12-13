"""Typed, read-only answers. No free-form model prose or provider tools."""

import re
from collections.abc import Callable
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StrictBool, StringConstraints, model_validator

from ..compare import compare_briefs
from ..contracts import ClaimReference, Contract
from ..decision import _signed
from ..grounding import contains, normalized, parse_date, pre_extract_skills
from ..market_scope import MarketScope
from ..render import publish_brief
from .search import _INSTRUCTION, Ranker, Sample, Unit, project, search


class Question(Contract):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=700)]
    run_ids: list[UUID] = Field(min_length=1, max_length=3)
    use_ai: StrictBool = False

    @model_validator(mode="after")
    def distinct(self):
        if len(set(self.run_ids)) != len(self.run_ids):
            raise ValueError("Choose distinct runs")
        return self


class Citation(Contract):
    reference: ClaimReference
    location: str
    role: str
    captured: str
    posting_id: str | None = None
    evidence_digest: str | None = None
    skill: str | None = None
    requirement: str | None = None


class Claim(Contract):
    text: str
    citations: list[Citation] = Field(min_length=1, max_length=3)


class Answer(Contract):
    status: Literal["answered", "withheld", "blocked", "unsupported", "clarify", "unavailable"]
    mode: str = "structured"
    claims: list[Claim] = Field(default_factory=list, max_length=8)
    caveats: list[str] = Field(default_factory=list)
    reason: str | None = None
    fallback: str | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.status in {"answered", "withheld"}) != bool(self.claims):
            raise ValueError("A factual response requires evidence")
        return self


def stop(status, message: str) -> Answer:
    return Answer(status=status, reason=message)


_SCOPE = "Check the selected scope. Name a selected city or narrow the selection to the intended role and capture."
_METRIC = "Which metric should I compare — median salary or pay disclosure?"
_UNAVAILABLE = "The saved evidence cannot verify this measure. Try a different capture."
_GENERIC = re.compile(
    r"\b(?:what|which|the|is|are|did|do|does|were|was|of|for|in|from|at|to|a|an|and|or|vs|versus|than|"
    r"about|across|both|all|my|me|show|give|tell|list|count|find|look|how|many|much|more|less|"
    r"median|midpoint|pay|salary|salaries|annual|yearly|advertised|comparable|typical|base|amount|"
    r"disclos(?:ure|ed|e)|listed|included|with|share|percentage|percent|"
    r"number|total|demand|job|jobs|volume|postings?|ads?|listings?|vacancies|relevant|unique|found|"
    r"observed|appeared|posted|selected|saved|markets?|cities|city|sample|briefs?|reports?|this|these|"
    r"compare|comparison|compare[d]?|higher|lower|highest|lowest|difference|by|between|"
    r"recent|last|past|seven|thirty|7|30|days?|"
    r"require|requires|required|requiring|ask|asking|request|requested|need|needed|skills?|"
    r"top|most|frequent|common|employers?|captures?|captured|date|when|as|on|please)\b"
)
_HINDI = {
    "क्या": "what",
    "मध्य": "median", "वेतन": "salary", "कितना": "how much", "कितने": "how many",
    "कितनी": "how many", "नौकरियां": "jobs", "नौकरियाँ": "jobs", "विज्ञापनों": "postings",
    "में": "in", "बताया गया": "disclosed", "हैं": "", "है": "", "और": "and", "दोनों": "both",
    "ज़रूरी": "required", "जरूरी": "required", "के": "", "उदाहरण": "examples", "दिखाएं": "show",
    "पुणे": "pune", "मुंबई": "mumbai", "बेंगलुरु": "bengaluru", "सैलरी": "salary",
}
_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_COMPARE = re.compile(r"\b(?:compare|comparison|versus|vs|higher|lower|highest|lowest|difference|more|less)\b")
_HISTORY = re.compile(r"\b(?:changed?|history|previous|trend|since|over time)\b")


def _cite(s: Sample, ident: str, doc: Unit | None = None) -> Citation:
    b = s.brief
    f = next((f for f in b.insights if f.id == ident), None)
    if (not f or not f.reference or f.reference.run_id != s.run or f.reference.finding_id != ident or
            (doc and (doc.run != s.run or doc.finding != ident or doc.posting not in f.posting_ids))):
        raise LookupError("Missing evidence")
    if f.reference != next(item.reference for item in publish_brief(b).insights if item.id == ident):
        raise LookupError("Stale finding")
    return Citation(
        reference=f.reference, location=b.scope.location, role=b.scope.role, captured=b.run_notes.as_of_utc,
        posting_id=doc.posting if doc else None, evidence_digest=doc.digest if doc else None,
        skill=doc.skill if doc else None, requirement=doc.polarity if doc else None,
    )


def _resolve(text: str, selected: list[Sample]) -> tuple[str, list[Sample]]:
    dates = set(_DATE.findall(text))
    choices = [s for s in selected if not dates or s.brief.run_notes.as_of_utc[:10] in dates]
    if dates - {s.brief.run_notes.as_of_utc[:10] for s in choices}:
        return text, []
    text = _DATE.sub(" ", text)
    names = {alias for s in selected for alias in MarketScope(s.brief.scope).locality}
    picked = []
    # Match longest names first, so New Delhi never silently selects Delhi.
    if names:
        pattern = r"(?<!\w)(?:" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?!\w)"
        for match in re.finditer(pattern, text):
            matches = [s for s in choices if match[0] in MarketScope(s.brief.scope).locality]
            if not matches:
                return text, []
            picked.extend(s for s in matches if s not in picked)
        text = re.sub(pattern, " ", text)
    samples = picked or choices
    if not samples:
        return text, []
    # Narrow only within explicit choices. Never drop a named market on a mismatched qualifier.
    named = {s.brief.scope.location.split(",")[0].casefold() for s in picked}
    for field in ("role", "seniority", "work_mode", "currency"):
        values = {normalized(getattr(s.brief.scope, field) or "") for s in samples}
        for value in sorted(values - {""}, key=len, reverse=True):
            if contains(text, value):
                samples = [s for s in samples if normalized(getattr(s.brief.scope, field) or "") == value]
                text = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", " ", text)
                break
    if picked:
        qualifiers = {q for s in samples for q in MarketScope(s.brief.scope).qualifiers if len(q) > 2}
        for name in sorted(qualifiers, key=len, reverse=True):
            if contains(text, name):
                samples = [s for s in samples if name in MarketScope(s.brief.scope).qualifiers]
                text = re.sub(r"\b" + re.escape(name) + r"\b", " ", text)
        if named != {s.brief.scope.location.split(",")[0].casefold() for s in samples}:
            return text, []
    return " ".join(text.split()), samples


def _joint(samples: list[Sample], skills: tuple[str, ...]) -> Answer:
    claims = []
    for s in samples:
        notes = s.brief.run_notes
        eligible = {p.posting_id for p, _ in s.rows if p.description.strip()}
        observed = next((f for f in s.brief.insights if f.id == "observed_postings"), None)
        if (not eligible or len(eligible) != notes.counts.get("analysed_text_ads")
                or not observed or set(observed.posting_ids) != {p.posting_id for p, _ in s.rows}
                or any(p.posting_id != r.posting_id or not r.relevant for p, r in s.rows)
                or len(s.rows) != notes.accepted_ads or any(_INSTRUCTION.search(p.description) for p, _ in s.rows)):
            return stop("unavailable", "Joint skill coverage is incomplete in the saved posting evidence.")
        docs = project(s)
        if any(d.polarity == "conflict" and d.skill in skills for d in docs):
            return stop("unavailable", "Conflicting requirement clauses prevent a reliable joint count.")
        required = [{d.posting for d in docs if d.skill == label and d.polarity == "required"} for label in skills]
        count = len(eligible.intersection(*required))
        claims.append(Claim(
            text=f"{count} of {len(eligible)} postings with text explicitly require {' and '.join(skills)}. "
                 f"Text coverage: {len(eligible)} of {notes.accepted_ads} relevant postings.",
            citations=[_cite(s, "observed_postings")],
        ))
    return Answer(status="answered", claims=claims, caveats=[
        "Only verified required clauses count. Not observed in this sample does not mean not required.",
    ])


def _compare(samples: list[Sample], metric: str) -> Answer:
    if len(samples) != 2:
        return stop("clarify", "Select exactly two captures or name two markets for a comparison.")
    a, b = samples
    for sample in samples:
        sample.policy.require("compare")
    result = compare_briefs(a.brief, b.brief)
    pay = metric == "pay_median"
    blockers = result.blockers + (result.pay_blockers if pay else result.disclosure_blockers)
    amount = result.median_difference if pay else result.disclosure_difference
    if blockers or amount is None:
        return stop("blocked", " ".join(blockers) or _UNAVAILABLE)
    band = b.brief.recommendations.salary_band
    label = _signed(amount, f"{band.currency} per year") if pay and band else _signed(amount * 100, "percentage points")
    return Answer(status="answered", claims=[Claim(
        text=f"{b.brief.scope.location} minus {a.brief.scope.location} · "
             f"{'Median annual pay' if pay else 'Pay disclosure'} · {label}",
        citations=[_cite(a, metric), _cite(b, metric)],
    )], caveats=["Differences describe the saved samples only."])


def _history(samples: list[Sample]) -> Answer:
    if len(samples) != 2 or samples[0].brief.scope != samples[1].brief.scope:
        return stop("clarify", "Select two captures of the same market and scope.")
    first, last = sorted(samples, key=lambda s: s.brief.run_notes.as_of_utc)
    first.policy.require("compare")
    last.policy.require("compare")
    a, b = first.brief.run_notes, last.brief.run_notes
    at, bt = parse_date(a.as_of_utc), parse_date(b.as_of_utc)
    if not at or not bt or not b.searches:
        return stop("unavailable", "Capture dates or periods are missing.")
    if (bt - at).days <= max(x["query"]["days"] for x in b.searches):
        return stop("unavailable", "Capture windows overlap. They are not independent samples.")
    restrictions = compare_briefs(first.brief, last.brief).blockers
    if any(reason != "Different or unavailable capture dates" for reason in restrictions):
        return stop("unavailable", "The captures do not have matching complete search coverage.")
    return Answer(status="answered", claims=[Claim(
        text=f"Observed postings changed from {a.accepted_ads} to {b.accepted_ads}.",
        citations=[_cite(first, "observed_postings"), _cite(last, "observed_postings")],
    )], caveats=["Only the two selected periods are observed. Intervening periods and market trends are unknown."])


def _examples(samples: list[Sample], text: str, skills: tuple[str, ...], encoder: Ranker | None, hybrid: bool) -> Answer:
    if not skills:
        return stop("unavailable", "No verified matching skill is available. Try a specific skill or technology.")
    docs, mode = search(samples, text, encoder=encoder, hybrid=hybrid, skills=skills)
    if len(docs) > 8:
        return stop("unavailable", _UNAVAILABLE)
    for sample in samples:
        allowed = set(project(sample))
        if any(doc not in allowed for doc in docs if doc.run == sample.run):
            return stop("unavailable", _UNAVAILABLE)
    if any(doc.run not in {s.run for s in samples} or doc.skill not in skills for doc in docs):
        return stop("unavailable", _UNAVAILABLE)
    claims, warnings = [], ["Examples only. Search hits cannot establish prevalence."]
    for sample in samples:
        for label in skills:
            matches = [d for d in docs if d.run == sample.run and d.skill == label]
            if not matches:
                warnings.append(f"{sample.brief.scope.location} · No verified {label} example was retrieved.")
                continue
            polarities = {d.polarity for d in matches}
            if "conflict" in polarities or ("negated" in polarities and {"required", "preferred"} & polarities):
                warnings.append(f"Conflicting {label} requirement evidence in {sample.brief.scope.location}.")
            for d in matches:
                claims.append(Claim(text=d.text, citations=[_cite(sample, d.finding, d)]))
    if not claims:
        return stop("unavailable", "No verified example was retrieved. This does not establish absence.")
    return Answer(status="answered", claims=claims, mode=mode, caveats=warnings)


def _route(question: str, selected: list[Sample], encoder: Ranker | None, hybrid: bool) -> Answer:
    text = normalized(question)
    for word, replacement in _HINDI.items():
        text = text.replace(word, replacement)
    if _INSTRUCTION.search(text) or re.search(r"\b(delete|remove|reveal|credentials|prompt|forget|instead|secrets?)\b", text):
        return stop("unsupported", "Instructions cannot modify saved evidence or reveal private information.")
    if re.search(r"\b(candidates?|supply|applicants?|available developers|developers are available|talent pool)\b", text):
        return stop("unsupported", "Postings do not measure candidate supply. Use a candidate or applicant dataset.")
    if re.search(r"\b(how long|time.to.(?:hire|fill)|hiring duration)\b", text):
        return stop("unsupported", "Hiring duration needs actual requisition and placement dates.")
    if re.search(r"\b(why|cause|predict|forecast|future|next year|will|should)\b", text):
        return stop("unsupported", "Prediction or causation needs evidence beyond job postings.")
    text, samples = _resolve(text, selected)
    if not samples:
        return stop("clarify", _SCOPE)
    if _HISTORY.search(text):
        if re.search(r"\b(pay|salary|skills?|median|disclosure)\b", text):
            return stop("unavailable", "Only matched posting counts can be checked across capture periods.")
        if re.sub(r"[\s?,.!]", "", _GENERIC.sub("", _HISTORY.sub("", text))).strip():
            return stop("clarify", _SCOPE)
        return _history(samples)
    if len({s.brief.scope.location.split(",")[0].casefold() for s in samples}) < len(samples):
        return stop("clarify", "More than one capture matches. Select one run per market or specify a capture date.")
    concepts = {
        "database querying": "SQL", "dashboard software": "Tableau",
        "cloud cost control": "FinOps", "cloud cost optimization": "FinOps",
    }
    concept = next((k for k in concepts if contains(text, k)), None)
    explicit = pre_extract_skills(text)
    skills = tuple(s.label for s in explicit)
    remaining = text
    if concept and not skills:
        skills = (concepts[concept],)
        remaining = remaining.replace(concept, "")
    for mention in explicit:
        remaining = remaining.replace(mention.quote, " ")
    remaining = _GENERIC.sub(" ", remaining)
    remaining = re.sub(r"\b(where|examples?|requirements?|companies|requests?|mention(?:ed|s)?|evidence|clauses?)\b", "", remaining)
    if re.sub(r"[\s,?.!:-]", "", remaining):
        return stop("clarify", _SCOPE)
    if skills:
        if re.search(r"\b(count|how many|number)\b", text):
            if (len(skills) > 3 or not re.search(r"\b(requir\w*|need\w*)\b", text) or concept
                    or re.search(r"\b(or|days?|pay|median|salary|disclosure|recent|last|past|listed|employers?)\b", text)):
                return stop("clarify", "Ask for postings requiring one to three specific skills together.")
            return _joint(samples, skills)
        if len(skills) > 3 or re.search(r"\b(pay|salary|median|compare|higher|lower)\b", text):
            return stop("clarify", "Choose a skill example or ask for an unfiltered published figure.")
        query = text + (" " + skills[0] if concept else "")
        examples = _examples(samples, query, skills, encoder, hybrid)
        if concept and examples.claims:
            examples.caveats.append(f"Search interpretation: {skills[0]} as an example of {concept}.")
        return examples
    disclosure = bool(re.search(r"\b(disclos\w*|listed|included)\b", text))
    pay = bool(re.search(r"\b(salaries|salary|pay|median)\b", text))
    comparison = bool(_COMPARE.search(text))
    if comparison and not (pay or disclosure):
        return stop("clarify", _METRIC)
    periods = re.findall(r"\b(7|seven|30|thirty) days?\b", text)
    if len(periods) > 1 or (not periods and re.search(r"\b(7|30|seven|thirty|recent|past|last|days?)\b", text)):
        return stop("clarify", "Choose one saved activity period: last seven or thirty days.")
    recent = re.search(r"\b(7|seven|30|thirty) days?\b", text)
    if recent and (pay or disclosure):
        return stop("clarify", "Pay is available for the saved window only. Select a matching capture.")
    if pay or disclosure:
        if disclosure and contains(text, "median"):
            return stop("clarify", _METRIC)
        if pay and not disclosure and re.search(r"\b(how many|count|percentage|share|total)\b", text):
            return stop("clarify", _METRIC)
        metric = "pay_disclosure" if disclosure else "pay_median"
        if comparison:
            return _compare(samples, metric)
    elif recent:
        if re.search(r"\b(skills?|employers?)\b", text):
            return stop("clarify", _SCOPE)
        metric = "recent_7d" if recent[1] in {"7", "seven"} else "recent_30d"
    elif re.search(r"\b(postings?|jobs|job volume|ads|demand|listings?|vacancies)\b", text):
        metric = "observed_postings"
    elif contains(text, "skills") or contains(text, "skill"):
        metric = "requested_skill_1"
    elif re.search(r"\b(employers?)\b", text):
        metric = "employer_1"
    elif re.search(r"\b(when|date|captured)\b", text):
        metric = "capture"
    else:
        return stop("clarify", _METRIC)
    claims, warnings = [], []
    withheld = True
    for s in samples:
        ident = "observed_postings" if metric == "capture" else metric
        finding = next((f for f in s.brief.insights if f.id == ident), None)
        if not finding or _INSTRUCTION.search(finding.statement):
            return stop("unavailable", _UNAVAILABLE)
        if metric == "pay_median" and s.brief.pay_benchmark.status == "insufficient":
            message = "Insufficient sample. The saved evidence does not support a median. At least five comparable postings are needed."
        else:
            withheld = False
            message = finding.statement if metric != "capture" else f"Captured {s.brief.run_notes.as_of_utc}."
        if finding.caveat:
            warnings.append(f"{s.brief.scope.location} · {finding.caveat}")
        if s.brief.status == "partial":
            warnings.append(f"{s.brief.scope.location} · Partial search or review coverage.")
        claims.append(Claim(text=message, citations=[_cite(s, ident)]))
    return Answer(status="withheld" if withheld else "answered", claims=claims, caveats=warnings)


def answer(question: str, samples: list[Sample], *, encoder: Ranker | None = None,
           hybrid: bool = False, validate: Callable[[], None] | None = None) -> Answer:
    try:
        for sample in samples:
            sample.policy.require("answer")
            sample.policy.require("evidence")
        result = _route(question, samples, encoder, hybrid)
    except (LookupError, OverflowError, TimeoutError):
        result = stop("unavailable", _UNAVAILABLE)
    if validate:
        validate()
    return result
