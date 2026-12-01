from datetime import date
from decimal import Decimal

from claimstack.text import contains, dates_in, normalise, numbers_in, parse_date


def test_line_breaks_curly_quotes_and_case_do_not_decide_a_match():
    page = "1. Hail impacts were found on all slopes, with 8 to 12 bruises per 10 by\n   10 foot test square."
    assert contains(page, "with 8 to 12 bruises per 10 by 10 foot test")
    assert normalise("Ravi’s  REPORT") == "ravi's report"
    assert not contains(page, "")


def test_numbers_in_a_row():
    row = "16 WDW Window screen, 10 - 16 SF 12.00 EA 61.20 27.26 152.33 913.99 <330.00> 583.99"
    assert {Decimal("913.99"), Decimal("330.00"), Decimal("12.00")} <= numbers_in(row)
    assert Decimal("48312.40") in numbers_in("Replacement Cost Value 48,312.40")


def test_dates_in_us_and_letter_formats():
    assert dates_in("Date of loss: 09/03/2026") == {date(2026, 9, 3)}
    assert dates_in("Reported date of loss: September 3, 2026") == {date(2026, 9, 3)}
    assert dates_in("From 03/15/2026 to 03/15/2027") == {date(2026, 3, 15), date(2027, 3, 15)}
    assert parse_date("2026-09-03") == date(2026, 9, 3)
    assert parse_date("no date here") is None
