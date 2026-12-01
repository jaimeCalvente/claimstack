from decimal import Decimal

import pytest

from claimstack.money import cents, fmt, parse_amount


@pytest.mark.parametrize(("text", "expected"), [
    ("48,312.40", "48312.40"),
    ("$3,850.00", "3850.00"),
    ("(8,420.15)", "8420.15"),
    ("<1,450.00>", "1450.00"),
    ("47.90", "47.90"),
    (" 1 ", "1"),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "n/a", "12.3.4", "CLM-26-0871", None])
def test_parse_amount_rejects_non_numbers(text):
    assert parse_amount(text) is None


def test_cents_round_half_up_and_format():
    assert cents(Decimal("2.345")) == Decimal("2.35")
    assert fmt(Decimal("48312.4")) == "48,312.40"
