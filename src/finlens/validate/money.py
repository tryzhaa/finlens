from decimal import ROUND_HALF_UP, Decimal


def money(value: str | int | Decimal) -> Decimal:
    """Two-decimal amount. Floats are refused because they carry rounding error."""
    if isinstance(value, float):
        raise TypeError("money() does not accept floats; pass a str, int or Decimal")
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
