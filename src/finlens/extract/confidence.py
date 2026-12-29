"""Is each extracted value supported by the page, and does it pass the check that applies to it?"""
import re

from finlens.validate.gstin import is_valid_gstin

from .schema import AMOUNTS

_DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%b %d, %Y", "%d %B %Y")


def printed(value: str, text: str) -> bool:
    """As a whole word, so "1180.00" is not found inside "11180.00"."""
    return bool(re.search(rf"(?<![\w.]){re.escape(value)}(?![\w]|\.[0-9])", text, re.IGNORECASE))


def confidence(fields, text: str, vendors: dict) -> dict[str, str]:
    """`text` is the unmasked page text and `vendors` the names in the vendor master."""
    plain = re.sub(r"(?<=[0-9]),(?=[0-9])", "", text)
    adds_up = fields.subtotal + fields.cgst + fields.sgst + fields.igst == fields.total
    supported = {}
    for name, value in fields.model_dump().items():
        if value is None:
            supported[name] = True
        elif name in ("cgst", "sgst", "igst") and value == 0:
            # Zero is right only if no line for this tax shows an amount.
            charged = re.findall(rf"(?i)\b{name}\b[^\n]*?([0-9]+\.[0-9]{{2}})(?![0-9%])", plain)
            supported[name] = adds_up and not any(float(amount) for amount in charged)
        elif name in AMOUNTS:
            supported[name] = adds_up and (value == 0 or printed(f"{value:.2f}", plain))
        elif name in ("issue_date", "due_date"):
            supported[name] = any(printed(value.strftime(f), text) for f in _DATE_FORMATS)
        else:
            supported[name] = printed(value, text)
    supported["vendor"] = supported["vendor"] and fields.vendor in vendors
    if fields.vendor_gstin:
        supported["vendor_gstin"] = supported["vendor_gstin"] and is_valid_gstin(fields.vendor_gstin)
    return {name: "high" if ok else "low" for name, ok in supported.items()}
