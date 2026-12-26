"""Turn labelled spans into the same fields the LLM returns, so both are scored the same way."""
import re
from datetime import datetime

from finlens.extract.confidence import _DATE_FORMATS
from finlens.extract.schema import InvoiceFields

_LABELS = {"NUMBER": "number", "VENDOR": "vendor", "GSTIN": "vendor_gstin", "ISSUE_DATE": "issue_date",
           "DUE_DATE": "due_date", "CURRENCY": "currency", "SUBTOTAL": "subtotal", "CGST": "cgst",
           "SGST": "sgst", "IGST": "igst", "TOTAL": "total", "BANK_ACCOUNT": "bank_account",
           "PO_NUMBER": "po_number"}
_TAXES = ("cgst", "sgst", "igst")


def _date(value: str) -> str | None:
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    return None


def _amount(value: str) -> str | None:
    plain = value.strip().replace(",", "")
    return f"{float(plain):.2f}" if re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,2})?", plain) else None


def fields_from_spans(text: str, spans: list[tuple[int, int, str]]) -> dict:
    """The first span of each label wins. A tax with no span is zero; anything else missing is None."""
    values = dict.fromkeys(InvoiceFields.model_fields)
    seen = set()
    for start, end, label in sorted(spans):
        name = _LABELS.get(label)
        if not name or name in seen:
            continue
        seen.add(name)
        raw = text[start:end].strip()
        if name in ("issue_date", "due_date"):
            values[name] = _date(raw)
        elif name in (*_TAXES, "subtotal", "total"):
            values[name] = _amount(raw)
        else:
            values[name] = raw or None
    for name in _TAXES:
        if name not in seen:
            values[name] = "0.00"
    return values
