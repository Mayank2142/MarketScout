"""Check explicitly named geography in a question about a single saved market."""

import re

from .contracts import HiringRequest
from .grounding import contains, location_aliases, normalized

US_REGIONS = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california",
    "co": "colorado", "ct": "connecticut", "de": "delaware", "fl": "florida", "ga": "georgia",
    "hi": "hawaii", "id": "idaho", "il": "illinois", "in": "indiana", "ia": "iowa",
    "ks": "kansas", "ky": "kentucky", "la": "louisiana", "me": "maine", "md": "maryland",
    "ma": "massachusetts", "mi": "michigan", "mn": "minnesota", "ms": "mississippi",
    "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada", "nh": "new hampshire",
    "nj": "new jersey", "nm": "new mexico", "ny": "new york", "nc": "north carolina",
    "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon", "pa": "pennsylvania",
    "ri": "rhode island", "sc": "south carolina", "sd": "south dakota", "tn": "tennessee",
    "tx": "texas", "ut": "utah", "vt": "vermont", "va": "virginia", "wa": "washington",
    "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming", "dc": "district of columbia",
}
US_REGIONS.update({name: name for name in US_REGIONS.values()})

_COUNTRIES = {
    "us": {"us", "usa", "united states", "united states of america"},
    "gb": {"gb", "uk", "united kingdom", "great britain"},
    "in": {"in", "india"},
    "ca": {"canada"}, "au": {"australia"}, "nz": {"new zealand"}, "de": {"germany"},
    "fr": {"france"}, "it": {"italy"}, "nl": {"netherlands"}, "es": {"spain"},
    "at": {"austria"}, "be": {"belgium"}, "pl": {"poland"}, "br": {"brazil"},
    "sg": {"singapore"}, "za": {"south africa"}, "mx": {"mexico"}, "ch": {"switzerland"},
}
_REGIONS = {
    "gb": {"england", "scotland", "wales", "northern ireland"},
    "in": {
        "andhra pradesh", "arunachal pradesh", "assam", "bihar", "chhattisgarh", "goa", "gujarat",
        "haryana", "himachal pradesh", "jharkhand", "karnataka", "kerala", "madhya pradesh",
        "maharashtra", "manipur", "meghalaya", "mizoram", "nagaland", "odisha", "punjab",
        "rajasthan", "sikkim", "tamil nadu", "telangana", "tripura", "uttar pradesh",
        "uttarakhand", "west bengal", "delhi", "jammu and kashmir", "ladakh", "chandigarh",
    },
    "ca": {
        "alberta", "british columbia", "manitoba", "new brunswick", "newfoundland and labrador",
        "nova scotia", "ontario", "prince edward island", "quebec", "saskatchewan",
    },
}


def _words(text: str) -> str:
    text = re.sub(r"\b(?:[Uu]\.[Ss]\.(?:[Aa]\.)?|[Uu]\.[Kk]\.)", lambda m: m[0].replace(".", ""), text)
    return " ".join(re.findall(r"[^\W_]+(?:[-'’][^\W_]+)*", normalized(text)))


_ADMIN = {
    *(name for name in US_REGIONS if len(name) > 2),
    *(name for values in _COUNTRIES.values() for name in values if len(name) > 2),
    *(name for values in _REGIONS.values() for name in values),
}
_ADMIN_PATTERN = "|".join(re.escape(name) for name in sorted(_ADMIN, key=lambda name: (-len(name), name)))
_COUNTRY_PATTERN = "|".join(
    re.escape(name) for name in sorted(set().union(*_COUNTRIES.values()) - {"in"}, key=lambda name: (-len(name), name))
)
_ADMIN_MENTION = re.compile(rf"\b(?:in|near|across|from|around|for) (?:the )?({_ADMIN_PATTERN})\b")
_PLACE_WORD = r"(?:[^\W\da-z_][^\W_]*(?:[-'’][^\W_]+)*)"
_PROPER_PLACE = re.compile(
    rf"\b(?i:in|near|across|from|around)\s+(?:(?i:the)\s+)?(?P<place>{_PLACE_WORD}(?:\s+{_PLACE_WORD}){{0,3}})"
)


class MarketScope:
    def __init__(self, scope: HiringRequest):
        self.country = _COUNTRIES.get(scope.country, {scope.country})
        parts = [_words(part) for part in scope.location.split(",") if _words(part)]
        self.parts = [part for part in parts if part not in self.country] or parts
        self.locality = set(location_aliases(self.parts[0])) if self.parts else set()
        self.qualifiers = set(self.country)
        for part in self.parts[1:]:
            if scope.country == "us":
                region = US_REGIONS.get(part, part)
                self.qualifiers.update(name for name, canonical in US_REGIONS.items() if canonical == region)
            self.qualifiers.add(part)

    def matches(self, place: str, *, qualifier: bool = False) -> bool:
        name = _words(place)
        if not name:
            return False
        if name in self.locality or (qualifier and name in self.qualifiers):
            return True
        for city in self.locality:
            if name.startswith(city + " ") and self._qualifiers_match(name[len(city) + 1:]):
                return True
            if name.endswith(" " + city) and self._qualifiers_match(name[:-len(city) - 1]):
                return True
        return False

    def _qualifiers_match(self, text: str) -> bool:
        if text in self.qualifiers:
            return True
        return any(
            text.endswith(" " + country) and text[:-len(country) - 1] in self.qualifiers
            for country in self.country
        )

    def rejects(self, question: str) -> bool:
        text = _words(question)
        named_city = any(contains(text, city) for city in self.locality)
        for city in self.locality:
            nearby = rf"\b{re.escape(city)} ({_ADMIN_PATTERN})\b|\b({_ADMIN_PATTERN}) {re.escape(city)}\b"
            if any((match[1] or match[2]) not in self.qualifiers for match in re.finditer(nearby, text)):
                return True
            qualified_country = rf"\b{re.escape(city)}\s*,\s*(?:[^,?]{{1,45}},\s*)?({_COUNTRY_PATTERN})\b"
            if any(match[1].casefold() not in self.country for match in re.finditer(qualified_country, question, re.IGNORECASE)):
                return True
            postal = rf"\b{re.escape(city)}(?:\s*,\s*|\s+)([a-z]{{2}})\b"
            if any(
                match[1].casefold() in US_REGIONS and match[1].casefold() not in self.qualifiers
                for match in re.finditer(postal, question, re.IGNORECASE)
                if "," in match[0] or match[1].isupper() or match[1].casefold() not in {"in", "or", "as", "me"}
            ):
                return True
        if any(not self.matches(match[1], qualifier=named_city) for match in _ADMIN_MENTION.finditer(text)):
            return True
        return any(
            not self.matches(match["place"], qualifier=named_city) for match in _PROPER_PLACE.finditer(question)
        )

    def accepts_quotes(self, question: str, quotes: list[str]) -> bool:
        text = _words(question)
        named_city = any(contains(text, city) for city in self.locality)
        for quote in quotes:
            name = _words(quote)
            if name and contains(text, name):
                if not self.matches(name, qualifier=named_city):
                    return False
            elif name and not self.matches(name, qualifier=True):
                return False
            # The model sometimes echoes the saved scope. Only literal mentions can narrow it.
        return True

    def unqualified_question(self, question: str) -> str:
        """Remove a verified location suffix for the deterministic question patterns."""
        prefix, *suffix = re.split(r"\b(?:in|near|for)\s+", question, flags=re.IGNORECASE, maxsplit=1)
        return prefix if suffix and self.matches(suffix[0]) else question
