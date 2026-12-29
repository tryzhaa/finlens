"""Rules that need more than one invoice: the vendor master, earlier invoices and purchase orders.
The definitions are in docs/labeling.md. Code decides; no model is asked."""
import re
from statistics import median

from finlens.validate.checks import check


def _bare(number: str) -> str:
    return re.sub(r"[^a-z0-9]", "", number.casefold())


def assess(invoice, earlier: list, master: dict, orders: dict, approved: list | None = None,
           used_orders: set = frozenset()) -> set[str]:
    """`earlier` holds one InvoiceFields per earlier arrival, `approved` those a person or the rules accepted
    (default: all of them), `master` vendors by name, `orders` purchase orders by number and `used_orders`
    the numbers an earlier invoice already claimed."""
    vendor = master.get(invoice.vendor)
    found = check(invoice, vendor["state"] if vendor else None)
    if not vendor:
        found.add("unknown_vendor")
    elif not invoice.bank_account:
        found.add("missing_bank_account")
    elif invoice.bank_account != vendor["bank_account"]:
        found.add("bank_mismatch")

    if vendor and vendor.get("gstin") and invoice.vendor_gstin and invoice.vendor_gstin != vendor["gstin"]:
        found.add("gstin_mismatch")

    history = [d for d in earlier if d.vendor == invoice.vendor]
    # Only accepted invoices say what is usual, or queued ones could raise the bar for the next.
    usual = [d for d in (earlier if approved is None else approved) if d.vendor == invoice.vendor]
    if len(usual) >= 5 and invoice.total > 10 * median(d.total for d in usual):
        found.add("unusual_amount")
    copies = [d for d in history if (d.total, d.issue_date) == (invoice.total, invoice.issue_date)]
    if any(d.number == invoice.number for d in copies):
        found.add("duplicate")
    elif copies:
        found.add("near_duplicate")
    if "duplicate" not in found and any(_bare(d.number) == _bare(invoice.number) and d not in copies
                                        for d in history):
        found.add("repeated_number")

    if invoice.po_number:
        if invoice.po_number in used_orders:
            found.add("po_already_used")
        order = orders.get(invoice.po_number)
        if not order:
            found.add("po_not_found")
        elif (order["vendor"], order["total"]) != (invoice.vendor, invoice.total):
            found.add("po_mismatch")
    return found
