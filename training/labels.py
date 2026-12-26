"""Where each field is printed, worked out from how the generator drew the document."""
import re
from datetime import date

from data.gen.render import LAYOUTS


def spans(text: str, doc: dict) -> list[tuple[int, int, str]]:
    """(start, end, label) for every printed field. Raises if a value that must be there is not."""
    layout = LAYOUTS[doc["template"]]
    found = []

    def day(key):
        return date.fromisoformat(doc[key]).strftime(layout.date_format)

    def line(label, value, prefix, suffix=""):
        """The value on the one line that reads prefix + value, so equal numbers elsewhere are ignored."""
        match = re.search(rf"^{re.escape(prefix)}({re.escape(value)}){suffix}$", text, re.MULTILINE)
        if not match:
            raise ValueError(f"{doc['id']}: {label} not found as {prefix + value!r}")
        found.append((*match.span(1), label))
        return match

    line("VENDOR", doc["vendor"], "")
    if doc["vendor_gstin"]:
        line("GSTIN", doc["vendor_gstin"], "GSTIN: ")
    if doc["contact_person"]:
        line("PERSON", doc["contact_person"], "Contact: ")
    line("NUMBER", doc["number"], f"{layout.number}: ")
    line("ISSUE_DATE", day("issue_date"), f"{layout.issued}: ")
    line("DUE_DATE", day("due_date"), f"{layout.due}: ")
    if doc["doc_type"] == "invoice" and doc["po_number"]:
        line("PO_NUMBER", doc["po_number"], "PO Ref: ")

    currency = doc["currency"]
    taxes = [("CGST 9%", "cgst", "CGST"), ("SGST 9%", "sgst", "SGST"), ("IGST 18%", "igst", "IGST")]
    for label, key, entity in [("Subtotal", "subtotal", "SUBTOTAL"), *taxes, (layout.total, "total", "TOTAL")]:
        if key.endswith("gst") and float(doc[key]) == 0:
            continue
        match = line(entity, f"{float(doc[key]):,.2f}", f"{label} {currency} ")
        if key == "total":
            start = match.start() + len(label) + 1
            found.append((start, start + len(currency), "CURRENCY"))

    line("BANK_ACCOUNT", doc["bank_account"], "Bank A/c: ", suffix=r" IFSC: \S+")
    return sorted(found)
