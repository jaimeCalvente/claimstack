from claimstack.extract import extract_all
from claimstack.intake import read_claim
from claimstack.models import Check, ClaimFile
from claimstack.verify import verify_claim
from tests.conftest import BENTON, CASTILLO, WHITAKER, sample_paths


def read_and_check(claude, settings, claim_number) -> ClaimFile:
    paths = sample_paths(claim_number)
    claim = read_claim(claude, settings, claim_number, paths)
    extract_all(claude, settings, claim, paths[0].parent)
    verify_claim(claim)
    return claim


def by_field(claim: ClaimFile, doc_id: str) -> dict:
    return {f.field: f for f in claim.facts_of(doc_id)}


def test_every_estimate_value_is_verified_against_the_text_layer(claude, settings):
    claim = read_and_check(claude, settings, WHITAKER)
    estimate = by_field(claim, "WHITAKER_J_HAIL.pdf#1-4")
    quoted = [f for f in estimate.values() if f.check != Check.INFERRED]
    assert quoted and all(f.check == Check.VERIFIED for f in quoted)
    assert estimate["summary.rcv"].value == "48,312.40" and estimate["summary.rcv"].page == 4
    assert estimate["line.17.depreciation_type"].value == "non_recoverable"


def test_pages_of_a_split_document_are_pages_of_the_file(claude, settings):
    claim = read_and_check(claude, settings, WHITAKER)
    engineer = by_field(claim, "carrier_documents.pdf#3-4")
    assert engineer["author"].page == 4 and engineer["author"].check == Check.VERIFIED
    assert engineer["finding.1.text"].page == 3


def test_scans_go_to_a_reviewer_with_a_pointer_to_the_ledger(claude, settings):
    claim = read_and_check(claude, settings, WHITAKER)
    check = by_field(claim, "check_50214_scan.pdf#1-1")
    assert {f.check for f in check.values()} == {Check.VISUAL}
    assert "Matches payments.csv#1-1, payment.1.amount" in check["payment.1.amount"].note
    ledger = by_field(claim, "payments.csv#1-1")
    assert ledger["payment.1.amount"].check == Check.VERIFIED
    assert ledger["payment.1.paid_on"].value == "2026-09-26"


def test_photos_get_exif_dates_and_inferred_labels(claude, settings):
    claim = read_and_check(claude, settings, WHITAKER)
    photo = by_field(claim, "IMG_0415.jpg#1-1")
    assert photo["taken_at"].value == "2026-09-12T10:31:47" and photo["taken_at"].method == "exif"
    assert photo["lines"].value == "13" and photo["lines"].check == Check.INFERRED


def test_planted_mistakes_are_caught(claude, settings):
    claim = read_and_check(claude, settings, CASTILLO)
    engineer = by_field(claim, "engineer_report.pdf#1-2")
    assert engineer["finding.2.text"].check == Check.QUOTE_NOT_FOUND
    assert engineer["finding.1.text"].check == Check.VERIFIED
    policy = by_field(claim, "declarations.pdf#1-2")
    assert policy["coverage_b"].check == Check.VALUE_MISMATCH
    assert {f.id for f in claim.needs_review()} == {"engineer_report.pdf#1-2/finding.2.text",
                                                    "declarations.pdf#1-2/coverage_b"}


def test_benton_estimate_line_left_out_is_not_a_quote_problem(claude, settings):
    claim = read_and_check(claude, settings, BENTON)
    estimate = by_field(claim, "BENTON_H_HAIL.pdf#1-3")
    assert "line.6.rcv" not in estimate and estimate["line.7.rcv"].check == Check.VERIFIED
    assert claim.problems == []
