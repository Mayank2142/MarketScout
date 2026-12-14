"""Resolve questions within a stored brief without changing its run or evidence."""

import logging
import re
from collections import deque
from collections.abc import Callable
from threading import Lock
from time import monotonic
from typing import Literal

from pydantic import Field

from .config import ModelProvider, ModelSettings
from .contracts import Contract, Finding, MarketBrief, QuestionSelection, Translation
from .market_scope import MarketScope
from .models import ChatModels, ModelError
from .policy import check_report, model_transfer_allowed
from .render import publish_brief
from .salary import PAY_DISTRIBUTION_IDS

_LOG = logging.getLogger(__name__)
_MODEL_CALLS_PER_HOUR = 10
_CATALOGUE_LIMIT = 30
_HIRING_DURATION = re.compile(
    r"\btime[\s-]+to[\s-]+(?:hire|fill)\b"
    r"|\bhow (?:long|many (?:hours|days|weeks|months))[^?]{0,140}"
    r"\b(?:fill|hire|recruit)\b",
    re.IGNORECASE,
)

_COUNT = r"(?:how many|count(?: the)?|number of)"
_POSTINGS = r"(?:relevant |unique )?(?:job )?(?:postings|ads|listings)"
_RECENT = rf"(?:{_COUNT} {_POSTINGS} (?:appeared|were posted) in (?:the )?)?last "
_LOCAL_TOPICS = {
    r"(?:how much (?:demand|hiring activity) was observed|(?:observed )?demand)": ("observed_postings",),
    rf"(?:{_COUNT} )?{_POSTINGS}(?: were (?:found|observed))?": ("observed_postings",),
    r"(?:(?:show|list) )?(?:job|posting|ad|listing) (?:volume|count)": ("observed_postings",),
    r"(?:annual )?(?:pay|salary) midpoint": ("pay_median",),
    r"(?:(?:typical|median|annual) )?(?:annual )?(?:advertised |comparable )?(?:pay|salary)": ("pay_median",),
    r"(?:pay|salary) disclosure": ("pay_disclosure",),
    rf"(?:{_COUNT} {_POSTINGS}|what (?:share|percentage)(?: of {_POSTINGS})?) (?:disclosed|listed|included) (?:pay|salary)":
        ("pay_disclosure",),
    r"कितनी (?:नौकरियां|नौकरियाँ|postings|ads)(?: हैं)?": ("observed_postings",),
    r"(?:मध्य|median) (?:वेतन|सैलरी|salary|pay) (?:कितना|क्या) है": ("pay_median",),
    r"(?:pay|salary) disclosure (?:कितना|क्या) है": ("pay_disclosure",),
    r"कितने विज्ञापनों में (?:वेतन|सैलरी) बताया गया है": ("pay_disclosure",),
    r"(?:advertised )?(?:pay|salary) (?:range|band)": ("pay_q1", "pay_q3"),
    _RECENT + r"(?:7|seven) days|recent (?:postings|demand|activity)": ("recent_7d",),
    _RECENT + r"(?:30|thirty) days": ("recent_30d",),
    r"most requested skill|which skill was (?:most requested|required most)": ("requested_skill_1",),
    r"(?:(?:top |most )?(?:requested|required) skills|which skills (?:were|are) (?:most )?(?:requested|required))":
        ("requested_skill_1", "requested_skill_2", "requested_skill_3"),
    r"(?:(?:top|most cited|most mentioned) skill|(?:which|what) skill was (?:cited|mentioned)(?: (?:the )?most)?)":
        ("skill_1",),
    r"(?:(?:top |most cited |most mentioned )?skills|(?:which|what) skills were (?:cited|mentioned)(?: (?:the )?most)?)":
        ("skill_1", "skill_2", "skill_3"),
    r"(?:top )?employers|which employers (?:appeared|were observed)(?: (?:the )?most)?":
        ("employer_1", "employer_2", "employer_3"),
}


class QuestionAnswer(Contract):
    finding_ids: list[str] = Field(max_length=3)
    mode: Literal["saved", "ai"] = "saved"
    fallback: Literal["unavailable", "busy", "limit"] | None = None
    guard: Literal["market", "hiring_duration"] | None = Field(default=None, exclude=True)


def _saved_selection(brief: MarketBrief, question: str) -> list[str]:
    text = question.casefold().replace("’", "'").replace("what's", "what is")
    # Devanagari vowel signs and nasal marks are not part of Python's \w.
    text = " ".join(re.findall(r"[\w\u0900-\u0963]+", text))
    text = re.sub(r" (?:in|for|from) (?:this|the) (?:saved )?(?:brief|report|sample|search|market)$", "", text)
    text = re.sub(r"^what (?:is|was|are|were) (?:the )?", "", text)
    selected = next((ids for pattern, ids in _LOCAL_TOPICS.items() if re.fullmatch(pattern, text)), ())
    available = {item.id for item in _answerable_findings(brief)}
    return [ident for ident in selected if ident in available]


def _answerable_findings(brief: MarketBrief) -> list[Finding]:
    return [item for item in publish_brief(brief).insights
            if item.id not in PAY_DISTRIBUTION_IDS or item.value is not None]


def _model_catalogue(brief: MarketBrief) -> list[dict]:
    return [
        {
            "id": item.id, "statement": item.statement[:350], "confidence": item.confidence,
            "support_count": item.support_count, "denominator": item.denominator,
            "window": item.window[:120], "unit": item.unit[:80], "caveat": (item.caveat or "")[:250],
        }
        for item in _answerable_findings(brief)[:_CATALOGUE_LIMIT]
    ]


class BriefAssistant:
    def __init__(self, provider: ModelProvider = "gemini"):
        self.provider = provider
        self._slot = Lock()
        self._attempts: deque[float] = deque()

    def _settings(self):
        return ModelSettings.from_env() if self.provider == "gemini" else ModelSettings.from_env(self.provider)

    def _admit(self, reserve: Callable[[], bool] | None) -> bool:
        # Both language actions hold the same slot and share an hourly limit.
        now = monotonic()
        while self._attempts and now - self._attempts[0] >= 3600:
            self._attempts.popleft()
        if len(self._attempts) >= _MODEL_CALLS_PER_HOUR or (reserve and not reserve()):
            return False
        self._attempts.append(now)
        return True

    def translate(self, question: str, reserve: Callable[[], bool] | None) -> Translation:
        if not self._slot.acquire(blocking=False):
            raise ModelError("busy")
        try:
            model = ChatModels(self._settings(), timeout=8, max_tokens=1024)
            if not self._admit(reserve):
                raise ModelError("limit")
            result = Translation.model_validate(model.translate_question(question).payload)
            if (re.findall(r"\d+", result.question) != re.findall(r"\d+", question)
                    or re.search(r"[<>\x00-\x1f]|https?://", result.question, re.IGNORECASE)):
                raise ModelError("model_schema_invalid")
            return result
        finally:
            self._slot.release()

    def answer(
        self, brief: MarketBrief, question: str, *, use_ai: bool,
        reserve_model_call: Callable[[], bool] | None = None,
    ) -> QuestionAnswer:
        if _HIRING_DURATION.search(question):
            return QuestionAnswer(finding_ids=[], guard="hiring_duration")
        market = MarketScope(brief.scope)
        if market.rejects(question):
            return QuestionAnswer(finding_ids=[], guard="market")
        policy = check_report(brief, "answer")
        saved = QuestionAnswer(finding_ids=_saved_selection(brief, market.unqualified_question(question)))
        if not use_ai or brief.run_notes.fixture:
            return saved
        if not model_transfer_allowed(policy):
            saved.fallback = "unavailable"
            return saved
        catalogue = _model_catalogue(brief)
        if not catalogue:
            return saved
        if not self._slot.acquire(blocking=False):
            saved.fallback = "busy"
            return saved
        try:
            model = ChatModels(self._settings(), timeout=8, max_tokens=300)
            if not self._admit(reserve_model_call):
                saved.fallback = "limit"
                return saved
            result = model.answer_brief({
                "question": question,
                "scope": {
                    "role": brief.scope.role[:150], "location": brief.scope.location[:150],
                    "country": brief.scope.country, "days": brief.scope.days,
                    "seniority": (brief.scope.seniority or "")[:150], "work_mode": brief.scope.work_mode,
                    "currency": brief.scope.currency, "as_of_utc": brief.run_notes.as_of_utc,
                },
                "report_status": brief.status,
                "salary_band_available": any(item["id"] == "pay_median" for item in catalogue),
                "findings": catalogue,
            })
            selection = QuestionSelection.model_validate(result.payload)
            ids = selection.finding_ids
            expects_findings = not selection.insufficient_evidence
            if (bool(ids) != expects_findings or len(set(ids)) != len(ids)
                    or not set(ids).issubset({item["id"] for item in catalogue})):
                raise ModelError("question_selection_invalid")
            if ids and not market.accepts_quotes(question, selection.market_quotes):
                return QuestionAnswer(finding_ids=[], mode="ai", guard="market")
            _LOG.info("Brief question selected evidence input_tokens=%s output_tokens=%s",
                      result.input_tokens, result.output_tokens)
            return QuestionAnswer(finding_ids=ids, mode="ai")
        except (ValueError, ModelError) as error:
            _LOG.info("Brief question used saved findings error_type=%s", type(error).__name__)
            saved.fallback = "unavailable"
            return saved
        finally:
            self._slot.release()
