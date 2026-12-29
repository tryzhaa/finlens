"""Read the vendor, month and invoice number out of a question. Plain code: both lists are short and known."""
import re
from dataclasses import dataclass

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_ANY_MONTH = "|".join(_MONTHS)
# "may" is also a verb, so a month needs a year after it or "in"/"from" before it.
_MONTH = re.compile(rf"\b({_ANY_MONTH})\s+20\d\d\b|\b(?:in|from)\s+({_ANY_MONTH})\b", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w-])[A-Z]{3}-\d{4}-\d{3}(-R)?(?![\w-])", re.IGNORECASE)
_NAMED = re.compile(r"\b(?:from|by|did)\s+([A-Z][\w&]*(?:\s+[A-Z][\w&]*)*)")


@dataclass(frozen=True)
class Filters:
    vendor: str | None
    month: int | None
    number: str | None


def squash(text: str) -> str:
    return " ".join(text.split()).casefold()


def parse_filters(question: str, vendors: list[str]) -> Filters:
    asked = squash(question)
    vendor = next((v for v in vendors if squash(v) in asked), None)
    month = _MONTH.search(question)
    number = _NUMBER.search(question)
    return Filters(vendor, _MONTHS.index((month[1] or month[2]).lower()) + 1 if month else None,
                   number[0].upper() if number else None)


def unknown_vendor(question: str, vendors: list[str]) -> bool:
    """The question names a company after from/by/did, and it is not one we know."""
    if parse_filters(question, vendors).vendor:
        return False
    return any(found[1].split()[0].lower() not in _MONTHS for found in _NAMED.finditer(question))
