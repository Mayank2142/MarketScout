"""Normalize English counts only when attached to a unit of time."""

import re

_SMALL = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_VALUES = {word: n for n, word in enumerate(_SMALL)}
_VALUES.update({word: n * 10 for n, word in enumerate(_TENS, 2)})
_COUNT = rf"(?:{'|'.join(_SMALL)}|(?:{'|'.join(_TENS)})(?:[ -](?:{'|'.join(_SMALL[1:10])}))?)"
DURATION_COUNT = rf"(?:\d{{1,5}}|{_COUNT})"
_WRITTEN = re.compile(
    rf"\b{_COUNT}(?=[ -](?:(?:paid|working|calendar|business|unpaid) )?"
    r"(?:hours?|hrs?|days?|d|weeks?|wks?|w|months?)\b)"
)


def duration_count(value: str) -> int:
    if value.isdigit():
        return int(value)
    return sum(_VALUES[word] for word in re.split("[ -]", value))


def numeric_durations(text: str) -> str:
    """Input is normalized lowercase. Keep the original message for source spans."""
    return _WRITTEN.sub(lambda m: str(duration_count(m[0])), text)
