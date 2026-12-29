"""Read the vendor, month and invoice number out of a question. Plain code: both lists are short and known."""
import re
from dataclasses import dataclass

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_ANY_MONTH = "|".join(_MONTHS)
# "may" is also a verb, so a month needs a year after it or "in"/"from" before it.
_MONTH = re.compile(rf"\b({_ANY_MONTH})\s+20\d\d\b|\b(?:in|from)\s+({_ANY_MONTH})\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w-])[A-Z]{3}-\d{4}-\d{3}(-R)?(?![\w-])", re.IGNORECASE)
_YEAR = re.compile(r"(?<![\w-])(20\d\d)(?![\w-])")
_NAME = r"([A-Z][\w&]*(?:\s+[A-Z][\w&]*)*)"
_NAMED = re.compile(rf"\b(?:from|by|did|billed to|Which)\s+{_NAME}")
# Capitalised words that are not a company we should have heard of; the last two are the buyer.
_NOT_A_VENDOR = {"inr", "gst", "po", "demo"}


@dataclass(frozen=True)
class Filters:
    vendor: str | None
    month: int | None
    number: str | None
    year: int | None = None


def squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def parse_filters(question: str, vendors: list[str]) -> Filters:
    asked = squash(question)
    vendor = next((v for v in vendors if squash(v) in asked), None)
    month = _MONTH.search(question)
    number = _NUMBER.search(question)
    year = _YEAR.search(question)
    return Filters(vendor, _MONTHS.index((month[1] or month[2]).lower()) + 1 if month else None,
                   number[0].upper() if number else None, int(year[1]) if year else None)


def with_vendor_as_stored(question: str, vendor: str | None) -> str:
    """The model copies the spelling into SQL, so give it the stored one."""
    if not vendor:
        return question
    return re.sub(r"\s+".join(map(re.escape, vendor.split())), lambda _: vendor, question, flags=re.IGNORECASE)


def _is_name(found: str) -> bool:
    word = found.split()[0].lower()
    return word not in _NOT_A_VENDOR and not (len(word) >= 3 and any(m.startswith(word) for m in _MONTHS))


def unknown_vendor(question: str, vendors: list[str]) -> bool:
    """The question names a company, and it is not one we know."""
    if parse_filters(question, vendors).vendor:
        return False
    return any(_is_name(found[1]) for found in _NAMED.finditer(question))
