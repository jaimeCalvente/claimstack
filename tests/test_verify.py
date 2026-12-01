import pytest

from claimstack.models import Check, ClaimFile, DocKind, Document, Fact, Page, SourceFile
from claimstack.verify import check_fact, corroborate, value_fits

PAGE_TEXT = "Summary for Dwelling\nReplacement Cost Value 48,312.40\nLess Recoverable Depreciation (8,420.15)\n"


def claim_with(page_has_text=True) -> ClaimFile:
    source = SourceFile(name="est.pdf", sha256="x", media_type="application/pdf", pages=[
        Page(number=1, text="cover page of the estimate", has_text_layer=True),
        Page(number=2, text=PAGE_TEXT if page_has_text else "", has_text_layer=page_has_text)])
    doc = Document(id="est.pdf#1-2", file_name="est.pdf", kind=DocKind.ESTIMATE, title="Estimate", first_page=1,
                   last_page=2)
    return ClaimFile(claim_number="C1", files=[source], documents=[doc])


def fact(field="summary.rcv", value="48,312.40", page=2, quote="Replacement Cost Value 48,312.40") -> Fact:
    return Fact(id=f"est.pdf#1-2/{field}", document_id="est.pdf#1-2", field=field, value=value, page=page,
                quote=quote, check=Check.UNCHECKED)


@pytest.mark.parametrize(("field", "value", "quote", "fits"), [
    ("summary.rcv", "48,312.40", "Replacement Cost Value 48,312.40", True),
    ("summary.rcv", "48,321.40", "Replacement Cost Value 48,312.40", False),
    ("date_of_loss", "2026-09-03", "Reported date of loss: September 3, 2026", True),
    ("date_of_loss", "2026-09-04", "Date of loss: 09/03/2026", False),
    ("line.16.depreciation_type", "non_recoverable", "16 WDW Window screen 913.99 <330.00> 583.99", True),
    ("line.16.depreciation_type", "recoverable", "16 WDW Window screen 913.99 <330.00> 583.99", False),
    ("insured", "Jordan Whitaker", "Named insured: Jordan Whitaker", True),
    ("insured", "Jordan Whittaker", "Named insured: Jordan Whitaker", False),
])
def test_value_must_fit_its_quote(field, value, quote, fits):
    assert value_fits(field, value, quote) is fits


def test_quote_on_the_page_and_value_that_fits_is_verified():
    checked = check_fact(fact(), claim_with())
    assert checked.check == Check.VERIFIED and checked.method == "text_layer"


def test_quote_not_on_the_page():
    checked = check_fact(fact(quote="Replacement Cost Value 49,000.00", value="49,000.00"), claim_with())
    assert checked.check == Check.QUOTE_NOT_FOUND
    assert checked.note == "The quoted words are not on page 2"


def test_value_that_disagrees_with_its_quote():
    assert check_fact(fact(value="48,000.00"), claim_with()).check == Check.VALUE_MISMATCH


def test_page_outside_the_document():
    checked = check_fact(fact(page=3), claim_with())
    assert checked.check == Check.QUOTE_NOT_FOUND and "not part of this document" in checked.note


def test_scan_without_ocr_goes_to_a_reviewer():
    checked = check_fact(fact(), claim_with(page_has_text=False))
    assert checked.check == Check.VISUAL and "reviewer must confirm" in checked.note


def test_scan_with_ocr_that_finds_the_quote_is_verified():
    checked = check_fact(fact(), claim_with(page_has_text=False), ocr_text=lambda name, page: PAGE_TEXT)
    assert checked.check == Check.VERIFIED and checked.method == "ocr"


def test_scan_with_ocr_that_misses_the_quote_stays_visual():
    checked = check_fact(fact(), claim_with(page_has_text=False), ocr_text=lambda name, page: "Rep1acement C0st")
    assert checked.check == Check.VISUAL and "OCR could not find" in checked.note


def test_corroboration_adds_a_pointer_but_does_not_verify():
    claim = claim_with()
    claim.facts = [
        Fact(id="a/payment.1.amount", document_id="ledger", field="payment.1.amount", value="29,640.00", page=1,
             quote="...", check=Check.VERIFIED),
        Fact(id="b/payment.1.amount", document_id="check", field="payment.1.amount", value="29640.00", page=1,
             quote="$ 29,640.00", check=Check.VISUAL, note="Scanned page"),
    ]
    corroborate(claim)
    assert claim.facts[1].check == Check.VISUAL
    assert "Matches ledger, payment.1.amount, page 1" in claim.facts[1].note
