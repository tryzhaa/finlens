"""The fields pulled from one invoice."""
import re
from datetime import date
from decimal import Decimal

from pydantic import BaseModel, field_validator

from finlens.validate.money import money

AMOUNTS = ("subtotal", "cgst", "sgst", "igst", "total")
# Plain digits, Western grouping (1,234,567) or Indian grouping (12,34,567), at most 2 decimals.
# The 12-digit limit matches NUMERIC(14, 2) in the database.
_AMOUNT = re.compile(r"-?([0-9]{1,12}|[0-9]{1,3}(,[0-9]{3}){1,3}|[0-9]{1,2}(,[0-9]{2}){0,4},[0-9]{3})"
                     r"(\.[0-9]{1,2})?")


class InvoiceFields(BaseModel):
    number: str
    vendor: str
    vendor_gstin: str | None
    issue_date: date
    due_date: date
    currency: str
    subtotal: Decimal
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    total: Decimal
    bank_account: str | None
    po_number: str | None

    @field_validator(*AMOUNTS, mode="before")
    @classmethod
    def _amount(cls, value):
        """Accept "INR 4,800.00". Anything that could be read two ways is an error."""
        cleaned = re.sub(r"^[A-Z]{3}\s*", "", str(value).strip())
        if not _AMOUNT.fullmatch(cleaned) or len(cleaned.split(".")[0].replace(",", "").lstrip("-")) > 12:
            raise ValueError(f"not an amount: {value!r}")
        return money(cleaned.replace(",", ""))


def json_schema() -> dict:
    """What the model is asked to return: every field required, amounts and dates as strings."""
    text, optional = {"type": "string"}, {"type": ["string", "null"]}
    properties = {name: optional if name in ("vendor_gstin", "bank_account", "po_number") else text
                  for name in InvoiceFields.model_fields}
    for name in AMOUNTS:
        properties[name] = {"type": "string", "pattern": r"^[0-9]+\.[0-9]{2}$"}
    for name in ("issue_date", "due_date"):
        properties[name] = {"type": "string", "pattern": r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$"}
    return {"type": "object", "properties": properties, "required": list(properties)}
