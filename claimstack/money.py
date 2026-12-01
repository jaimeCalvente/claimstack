"""Money in Decimal. Amounts are read from document text, so parsing is forgiving about
commas, dollar signs and the brackets estimates put around deductions."""

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
_NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def parse_amount(text: str | None) -> Decimal | None:
    """'$1,234.50', '(8,420.15)' and '<1,450.00>' all give a positive Decimal; anything else gives None."""
    if text is None:
        return None
    cleaned = re.sub(r"[\s$,()<>]", "", str(text))
    if not _NUMBER.match(cleaned):
        return None
    try:
        return Decimal(cleaned)
    except InvalidOperation:
        return None


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    """48312.4 -> '48,312.40', the way the documents print money."""
    return f"{cents(value):,.2f}"


def total(values) -> Decimal:
    return sum(values, ZERO)
