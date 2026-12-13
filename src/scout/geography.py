"""Shared names and postal abbreviations for scope and provider validation."""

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

COUNTRIES = {
    "us": {"us", "usa", "united states", "united states of america"},
    "gb": {"gb", "uk", "united kingdom", "great britain"},
    "in": {"in", "india"},
    "ca": {"canada"}, "au": {"australia"}, "nz": {"new zealand"}, "de": {"germany"},
    "fr": {"france"}, "it": {"italy"}, "nl": {"netherlands"}, "es": {"spain"},
    "at": {"austria"}, "be": {"belgium"}, "pl": {"poland"}, "br": {"brazil"},
    "sg": {"singapore"}, "za": {"south africa"}, "mx": {"mexico"}, "ch": {"switzerland"},
}
