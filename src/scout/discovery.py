"""Conservative India discovery drafts. Never dispatch a translated request."""
import re

from .contracts import HiringRequest, Translation
from .graph import catalog_intake
from .grounding import normalized
from .india import CITY_NAMES, CITY_PATTERN, ROLE_PATTERN, ROLES, title_key
from .shared import SharedError

WORDS = {
    "सॉफ्टवेयर इंजीनियर": "software engineer", "सॉफ्टवेयर डेवलपर": "software developer",
    "डेवलपर": "developer", "डेटा एनालिस्ट": "data analyst", "डेटा विश्लेषक": "data analyst",
    "वित्तीय विश्लेषक": "financial analyst", "फाइनेंस एनालिस्ट": "finance analyst",
    "प्रोडक्ट मैनेजर": "product manager", "उत्पाद प्रबंधक": "product manager",
    "मैकेनिकल इंजीनियर": "mechanical engineer", "सिविल इंजीनियर": "civil engineer",
    "पंजीकृत नर्स": "registered nurse", "चार्टर्ड अकाउंटेंट": "chartered accountant",
    "फ्रंटएंड डेवलपर": "frontend developer", "बैकएंड डेवलपर": "backend developer",
    "दिल्ली एनसीआर": "delhi ncr", "नई दिल्ली": "new delhi", "दिल्ली": "delhi",
    "नोएडा": "noida", "गुड़गांव": "gurugram", "गुरुग्राम": "gurugram",
    "मुंबई": "mumbai", "पुणे": "pune", "बेंगलुरु": "bengaluru", "बैंगलोर": "bangalore",
    "हैदराबाद": "hyderabad", "चेन्नई": "chennai", "कोलकाता": "kolkata", "जयपुर": "jaipur",
    "भारत": "india", "पूरे भारत": "india", "घर से": "remote", "रिमोट": "remote",
    "हाइब्रिड": "hybrid", "सीनियर": "senior", "जूनियर": "junior", "वरिष्ठ": "senior",
    "पिछले": "past", "पिछले दिनों": "past days", "दिन": "days", "दिनों": "days",
    "din": "days", "dino": "days", "pichle": "past", "pichhle": "past",
    "रुपये": "INR", "भारतीय रुपये": "INR", "आईएनआर": "INR", "सिर्फ": "only",
}
FILL = ["mein", "me", "mai", "ke", "ki", "ka", "liye", "dikhao", "dikhaye", "chahiye", "chahie", "naukri", "naukriyan", "batao", "hain", "hai", "karo", "में", "के", "की", "का", "लिए", "दिखाओ", "दिखाएं", "चाहिए", "नौकरी", "नौकरियां", "नौकरियाँ", "बताओ", "हैं", "है", "करें", "खोजें"]
WORDS.update(dict.fromkeys(FILL, " "))
_CUES = {normalized(k): v for k, v in WORDS.items()}
_PATTERN = re.compile(r"(?<![\w\u0900-\u097f])(?:" + "|".join(
    re.escape(k) for k in sorted(_CUES, key=len, reverse=True)) + r")(?![\w\u0900-\u097f])")


def _resolve(text):
    if not re.search(r"\bindia\b", text) and not CITY_PATTERN.search(text):
        return None
    raw = catalog_intake({"request": text, "exchanges": []}).payload.get("scope")
    return HiringRequest.model_validate(raw) if raw else None


def draft(original: str, translation: Translation | None = None):
    raw = normalized(original).translate(str.maketrans("०१२३४५६७८९", "0123456789"))
    if re.search(r"(?:नहीं|मत |छोड़|बिना|या |और |[₹$€£]|\b(?:not|except|nahi|nahin|bina|ya|or|aur|usd|eur|gbp|lpa|lakh|crore)\b)", raw):
        raise SharedError("discovery_unclear", 422)
    local = normalized(_PATTERN.sub(lambda m: " " + _CUES[m[0]] + " ", raw))
    local = re.sub(r"\binr\b", ", INR,", local).strip(" ,")
    text = local if translation is None else normalized(translation.question)
    scope = _resolve(text)
    if not scope or scope.country != "in" or scope.currency not in (None, "INR"):
        raise SharedError("discovery_unclear", 422)
    if translation:
        known = _resolve(local)
        cities = {CITY_NAMES[m[0]] for m in CITY_PATTERN.finditer(title_key(local))}
        roles = {ROLES[m[0]].title for m in ROLE_PATTERN.finditer(title_key(local))}
        if ((known and known != scope) or (cities and cities != {scope.location})
                or (roles and roles != {scope.role}) or ("INR" in local) != (scope.currency == "INR")
                or re.findall(r"\d+", local) != re.findall(r"\d+", text)):
            raise SharedError("discovery_unclear", 422)
    request = ", ".join(filter(None, [
        " ".join(filter(None, [scope.seniority, scope.role])), scope.location,
        "India" if scope.location != "India" else None, scope.work_mode,
        f"past {scope.days} days" if scope.days else None, scope.currency,
    ]))
    if _resolve(normalized(request)) != scope:
        raise SharedError("discovery_unclear", 422)
    return {"original": original, "draft": request, "method": "Gemini" if translation else "Local glossary"}
