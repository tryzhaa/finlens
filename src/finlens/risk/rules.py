"""Rules that need more than one invoice: the vendor master, earlier invoices and purchase orders.
The definitions are in docs/labeling.md. Code decides; no model is asked."""
from statistics import median

from finlens.validate.checks import check


def assess(invoice, earlier: list, master: dict, orders: dict) -> set[str]:
    """`earlier` holds one InvoiceFields per earlier arrival, `master` vendors by name, `orders` purchase
    orders by number."""
    vendor = master.get(invoice.vendor)
    found = check(invoice, vendor["state"] if vendor else None)
    if not vendor:
        found.add("unknown_vendor")
    elif not invoice.bank_account:
        found.add("missing_bank_account")
    elif invoice.bank_account != vendor["bank_account"]:
        found.add("bank_mismatch")

    history = [d for d in earlier if d.vendor == invoice.vendor]
    if len(history) >= 5 and invoice.total > 10 * median(d.total for d in history):
        found.add("unusual_amount")
    copies = [d for d in history if (d.total, d.issue_date) == (invoice.total, invoice.issue_date)]
    if any(d.number == invoice.number for d in copies):
        found.add("duplicate")
    elif copies:
        found.add("near_duplicate")

    if invoice.po_number:
        order = orders.get(invoice.po_number)
        if not order:
            found.add("po_not_found")
        elif (order["vendor"], order["total"]) != (invoice.vendor, invoice.total):
            found.add("po_mismatch")
    return found
