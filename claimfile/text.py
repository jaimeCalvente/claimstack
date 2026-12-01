"""Comparing quotes with page text, and finding the numbers and dates inside a quote."""

import re
import unicodedata
from datetime import date, datetime
from decimal import Decimal

_SPACE = re.compile(r"\s+")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_SAME = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                       " ": " "})
# US documents write 09/03/2026 for 3 September; letters spell the month out.
_DATE_PATTERNS = [
    (re.compile(r"\b\d{4}-\d{2}-\d{2}\b"), ("%Y-%m-%d",)),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{4}\b"), ("%m/%d/%Y",)),
    (re.compile(r"\b\d{1,2}/\d{1,2}/\d{2}\b"), ("%m/%d/%y",)),
    (re.compile(r"\b[A-Z][a-z]+\.? \d{1,2}, \d{4}\b"), ("%B %d, %Y", "%b %d, %Y", "%b. %d, %Y")),
    (re.compile(r"\b\d{1,2} [A-Z][a-z]+ \d{4}\b"), ("%d %B %Y", "%d %b %Y")),
    (re.compile(r"\b\d{4}:\d{2}:\d{2} \d{2}:\d{2}:\d{2}\b"), ("%Y:%m:%d %H:%M:%S",)),  # EXIF
]


def normalise(text: str) -> str:
    """Same characters, same spacing, same case: line breaks and curly quotes never decide a match."""
    text = unicodedata.normalize("NFKC", text).translate(_SAME)
    return _SPACE.sub(" ", text).strip().casefold()


def contains(haystack: str, needle: str) -> bool:
    needle = normalise(needle)
    return bool(needle) and needle in normalise(haystack)


def numbers_in(text: str) -> set[Decimal]:
    return {Decimal(m.replace(",", "")) for m in _NUMBER.findall(text)}


def dates_in(text: str) -> set[date]:
    found = set()
    for pattern, formats in _DATE_PATTERNS:
        for match in pattern.finditer(text):
            for fmt in formats:
                try:
                    found.add(datetime.strptime(match.group(0), fmt).date())
                    break
                except ValueError:
                    continue
    return found


def parse_date(value: str) -> date | None:
    dates = dates_in(value)
    return next(iter(dates)) if len(dates) == 1 else None
