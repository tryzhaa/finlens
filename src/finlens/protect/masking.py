"""Swap personal details for placeholders before text reaches a model or an index.

Business identifiers (vendor name, vendor GSTIN) are kept: questions and checks need them.
"""
import re
from dataclasses import dataclass

from presidio_analyzer import Pattern, PatternRecognizer

# A number after one of these labels is a business number, not a personal one.
_BUSINESS_LABEL = (r"\b(PO|P\.O\.|Order|Invoice|Inv|Bill|Reference|Ref|Document|Doc|Ack|Way[ -]Bill|IRN)\b\.?"
                   r"([ \t]*(Ref|No|Number)\b\.?)?[ \t]*[:#-]?[ \t]*")
LABELLED_NUMBER = re.compile(_BUSINESS_LABEL + r"[0-9]+", re.IGNORECASE)

# Earlier kinds win where two overlap: an email also looks like the start of a UPI id.
_PATTERNS = {
    "EMAIL": r"(?<![\w.+-])[\w.+-]+@[\w-]+(\.[\w-]+)+",
    "UPI": r"(?<![\w.-])[\w.-]+@[a-z]{2,}(?![\w-]|\.\w)",
    "BANK_ACCOUNT": r"(?<=\b(A/c|Account|Acct|Acc)\b\.?([ \t]*(No|Number)\b\.?)?[ \t]*[:#-]?[ \t]*)"
                    r"[0-9]([ -]?[0-9]){8,17}(?![0-9])",
    "AADHAAR": r"(?<![\w-])[0-9]{4}[ -][0-9]{4}[ -][0-9]{4}(?![\w-])|(?<=Aadhaar[ \t]*:?[ \t]*)[0-9]{12}\b",
    "PHONE": r"(?<![\w+])((\(\+91\)|\+91|91|0)[ -]?)?[6-9]([ -]?[0-9]){9}(?!\w|\.[0-9])",
    # A GSTIN contains a PAN, but with digits on both sides, so the word boundaries skip it.
    "PAN": r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    # Only labelled names. The general spaCy model flagged "Bill" and "GSTIN" as people.
    "PERSON": r"(?<=\b(Contact([ \t]+Person)?|Attn|Attention)[ \t]*:[ \t]*)[^\s<][^\n]*",
    # Any other long run of digits may be an account or an identity number. Last, so named kinds win.
    "LONG_NUMBER": rf"(?<!{_BUSINESS_LABEL})(?<![\w.,/+-])[0-9]{{9,18}}(?![\w/-]|[.,][0-9])",
}
_RECOGNIZERS = [
    PatternRecognizer(supported_entity=kind, patterns=[Pattern(kind, regex, 1.0)],
                      global_regex_flags=re.IGNORECASE | re.MULTILINE)
    for kind, regex in _PATTERNS.items()
]
_TOKEN = re.compile(r"<?([A-Z_]+_[0-9]+)>?")


@dataclass(frozen=True)
class Masked:
    text: str
    vault: dict[str, tuple[str, str]]  # token -> (kind, original value)


def mask(text: str) -> Masked:
    spans: list[tuple[int, int, str]] = []
    for recognizer in _RECOGNIZERS:
        kind = recognizer.supported_entities[0]
        for found in recognizer.analyze(text, [kind]):
            if all(found.end <= start or found.start >= end for start, end, _ in spans):
                spans.append((found.start, found.end, kind))

    vault: dict[str, tuple[str, str]] = {}
    tokens: dict[tuple[str, str], str] = {}
    pieces, last = [], 0
    for start, end, kind in sorted(spans):
        key = (kind, text[start:end])
        if key not in tokens:
            tokens[key] = f"<{kind}_{sum(k == kind for k, _ in tokens) + 1}>"
            vault[tokens[key]] = key
        pieces += [text[last:start], tokens[key]]
        last = end
    return Masked("".join(pieces) + text[last:], vault)


def unmask(value: str | None, vault: dict) -> str | None:
    """The original behind a placeholder, or None for a placeholder that was never issued."""
    if value is None or not (match := _TOKEN.fullmatch(value.strip())):
        return value
    entry = vault.get(f"<{match[1]}>")
    return entry[1] if entry else None
