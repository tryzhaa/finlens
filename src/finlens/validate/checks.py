"""Checks that need only one invoice. Rules that compare with earlier invoices are in the risk step."""
from finlens.validate.gstin import is_valid_gstin


def check(fields, vendor_state: str | None, buyer_state: str = "32") -> set[str]:
    """The names of the rules in docs/labeling.md that this invoice breaks."""
    found = set()
    if fields.subtotal + fields.cgst + fields.sgst + fields.igst != fields.total:
        found.add("tampered_total")
    taxes = (fields.cgst, fields.sgst, fields.igst)
    if fields.total <= 0 or fields.subtotal <= 0 or any(tax < 0 for tax in taxes):
        found.add("non_positive_amount")
    if fields.due_date < fields.issue_date:
        found.add("due_before_issue")
    if not fields.vendor_gstin:
        found.add("missing_tax_id")
    elif not is_valid_gstin(fields.vendor_gstin):
        found.add("invalid_tax_id")
    if fields.currency != "INR":
        found.add("wrong_currency")
    if vendor_state:
        same_state = vendor_state == buyer_state
        wrong = fields.igst if same_state else fields.cgst or fields.sgst
        if wrong or (same_state and fields.cgst != fields.sgst):
            found.add("wrong_tax_type")
    return found
