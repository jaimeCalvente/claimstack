"""Code decides what counts as a fact: the quote must be on the cited page, and the value must
agree with the quote. A page with no text layer cannot be checked this way, so its facts go to a
reviewer, unless local OCR can find the quote."""

from collections.abc import Callable
from functools import cache
from pathlib import Path

from claimstack.models import TRUSTED, Check, ClaimFile, Fact
from claimstack.money import parse_amount
from claimstack.ports import Ocr
from claimstack.text import contains, dates_in, numbers_in, parse_date

NUMBER_FIELDS = {"quantity", "unit_price", "tax", "overhead_profit", "rcv", "depreciation", "acv", "amount",
                 "line_item_total", "recoverable_depreciation", "non_recoverable_depreciation", "deductible",
                 "net_claim", "coverage_a", "coverage_b", "coverage_c", "coverage_d", "deductible_all_peril",
                 "deductible_wind_hail_pct", "deductible_wind_hail_amount"}
DATE_FIELDS = {"date_of_loss", "report_date", "period_start", "period_end", "paid_on"}


def value_fits(field: str, value: str, quote: str) -> bool:
    name = field.rsplit(".", 1)[-1]
    if name in NUMBER_FIELDS:
        amount = parse_amount(value)
        return amount is not None and amount in numbers_in(quote)
    if name in DATE_FIELDS:
        day = parse_date(value)
        return day is not None and day in dates_in(quote)
    if name == "depreciation_type":
        return ("(" in quote) if value == "recoverable" else ("<" in quote)
    return contains(quote, value)


OcrText = Callable[[str, int], str | None]


def check_fact(fact: Fact, claim: ClaimFile, ocr_text: OcrText | None = None) -> Fact:
    doc = claim.document(fact.document_id)
    if fact.page not in doc.pages:
        return fact.model_copy(update={"check": Check.QUOTE_NOT_FOUND,
                                       "note": f"Page {fact.page} is not part of this document "
                                               f"(pages {doc.first_page}-{doc.last_page})"})
    page = claim.file(doc.file_name).page(fact.page)
    if page.has_text_layer:
        text, method = page.text, "text_layer"
    else:
        text = ocr_text(doc.file_name, fact.page) if ocr_text else None
        method = "ocr"
        if not text or not contains(text, fact.quote):
            note = "Scanned page with no text layer: a reviewer must confirm this against the image"
            if text:
                note += " (local OCR could not find the quote)"
            return fact.model_copy(update={"check": Check.VISUAL, "method": "", "note": note})
    if not contains(text, fact.quote):
        return fact.model_copy(update={"check": Check.QUOTE_NOT_FOUND, "method": method,
                                       "note": f"The quoted words are not on page {fact.page}"})
    if not value_fits(fact.field, fact.value, fact.quote):
        return fact.model_copy(update={"check": Check.VALUE_MISMATCH, "method": method,
                                       "note": f"The value {fact.value!r} is not what the quoted words say"})
    return fact.model_copy(update={"check": Check.VERIFIED, "method": method, "note": ""})


def _same_value(a: Fact, b: Fact) -> bool:
    x, y = parse_amount(a.value), parse_amount(b.value)
    if x is not None and y is not None:
        return x == y
    return a.value.strip().casefold() == b.value.strip().casefold()


def corroborate(claim: ClaimFile) -> None:
    """Point a reviewer at a checked fact elsewhere that says the same. It stays visual until confirmed."""
    trusted = [f for f in claim.facts if f.check in TRUSTED]
    for index, f in enumerate(claim.facts):
        if f.check != Check.VISUAL:
            continue
        name = f.field.rsplit(".", 1)[-1]
        match = next((t for t in trusted if t.document_id != f.document_id
                      and t.field.rsplit(".", 1)[-1] == name and _same_value(f, t)), None)
        if match:
            claim.facts[index] = f.model_copy(update={"note": f"{f.note}. Matches {match.document_id}, "
                                                              f"{match.field}, page {match.page}"})


def verify_claim(claim: ClaimFile, ocr: Ocr | None = None, folder: Path | None = None) -> None:
    # OCR is slow, so each page is read at most once.
    ocr_text = cache(lambda file_name, page: ocr.read_page(folder / file_name, page)) if ocr and folder else None
    claim.facts = [check_fact(f, claim, ocr_text) if f.check == Check.UNCHECKED else f for f in claim.facts]
    corroborate(claim)
