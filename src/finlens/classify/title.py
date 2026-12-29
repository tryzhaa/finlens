"""Which kind of document is this? The title says so; the trained classifiers did worse on new layouts."""
import re


def title_rule(text: str) -> str:
    title = text.split("\n", 1)[0].lower()
    for word, kind in (("purchase order", "purchase_order"), ("credit", "credit_note"), ("receipt", "receipt")):
        if word in title:
            return kind
    return "invoice"


_TITLES = {
    "tax invoice": "invoice", "invoice": "invoice", "gst invoice": "invoice", "sales invoice": "invoice",
    "tax invoice - original": "invoice", "purchase order": "purchase_order", "credit note": "credit_note",
    "payment receipt": "receipt", "receipt": "receipt",
}
_OTHER_KINDS = ("credit note", "debit note", "quotation", "pro forma invoice", "proforma invoice", "estimate",
                "delivery challan", "statement of account", "purchase order", "receipt", "payment receipt")


def _plain(line: str) -> str:
    return " ".join(re.sub(r"\s*-\s*", " - ", line.casefold()).split())


def document_kind(text: str) -> str:
    """Only a title seen before counts. Anything else, or a second kind named near the top, is "unknown",
    which the agent checks as an invoice and queues. The sender chooses the title, so it never skips a check."""
    lines = [_plain(line) for line in text.split("\n") if line.strip()][:6]
    kind = _TITLES.get(lines[0], "unknown") if lines else "unknown"
    if any(line in _OTHER_KINDS and _TITLES.get(line) != kind for line in lines):
        return "unknown"
    return kind
