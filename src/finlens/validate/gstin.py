"""GSTIN: 2-digit state, 10-character PAN, entity, 'Z', check digit."""
import re

_ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
_FORMAT = re.compile(r"[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]")


def check_digit(first14: str) -> str:
    total = sum(sum(divmod(_ALPHABET.index(c) * (1 + i % 2), 36)) for i, c in enumerate(first14))
    return _ALPHABET[(36 - total % 36) % 36]


def make_gstin(state: str, pan: str, entity: str = "1") -> str:
    first14 = f"{state}{pan}{entity}Z"
    return first14 + check_digit(first14)


def is_valid_gstin(value: str | None) -> bool:
    return bool(value) and bool(_FORMAT.fullmatch(value)) and check_digit(value[:14]) == value[14]
