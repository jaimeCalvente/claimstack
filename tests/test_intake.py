from io import BytesIO

import pytest
from pypdf import PdfReader

from claimstack.classify import Part, ranges_problem
from claimstack.intake import csv_kind, read_claim
from claimstack.models import DocKind
from claimstack.pdftext import pdf_pages, read_file
from tests.conftest import BENTON, CASTILLO, WHITAKER, expected, sample_paths


def test_text_layer_is_found_only_on_real_text_pages():
    folder = sample_paths(WHITAKER)[0].parent
    estimate = read_file(folder / "WHITAKER_J_HAIL.pdf")
    assert len(estimate.pages) == 4 and all(p.has_text_layer for p in estimate.pages)
    assert "Replacement Cost Value 48,312.40" in estimate.pages[3].text
    check = read_file(folder / "check_50214_scan.pdf")
    assert not check.pages[0].has_text_layer
    photo = read_file(folder / "IMG_0412.jpg")
    assert photo.media_type == "image/jpeg" and not photo.pages[0].has_text_layer


def test_pdf_pages_cuts_out_one_document():
    folder = sample_paths(WHITAKER)[0].parent
    data = pdf_pages(folder / "carrier_documents.pdf", 3, 4)
    reader = PdfReader(BytesIO(data))
    assert len(reader.pages) == 2
    assert "Patel Structural Engineering" in reader.pages[0].extract_text()


@pytest.mark.parametrize(("ranges", "problem"), [
    ([(1, 2), (3, 4)], None),
    ([(1, 2)], "the documents cover 2 of 4 pages"),
    ([(1, 2), (2, 4)], "pages 2-4 do not follow on from page 2"),
    ([(2, 4)], "pages 2-4 do not follow on from page 0"),
])
def test_page_ranges_must_cover_the_file_once(ranges, problem):
    parts = [Part(kind=DocKind.OTHER, title="x", first_page=a, last_page=b) for a, b in ranges]
    assert ranges_problem(parts, 4) == problem


def test_csv_kind_from_header():
    assert csv_kind("date,payer,amount,check_number\n") == DocKind.PAYMENT
    assert csv_kind("Description,Quantity,Unit,RCV,ACV\n") == DocKind.ESTIMATE
    assert csv_kind("name,phone\n") == DocKind.OTHER


@pytest.mark.parametrize("claim_number", [WHITAKER, CASTILLO, BENTON])
def test_intake_finds_the_expected_documents(claude, settings, claim_number):
    claim = read_claim(claude, settings, claim_number, sample_paths(claim_number))
    found = {(d.id, d.kind.value) for d in claim.documents}
    assert found == {(d["id"], d["kind"]) for d in expected(claim_number)["documents"]}
    assert claim.problems == []


def test_combined_pdf_is_split(claude, settings):
    claim = read_claim(claude, settings, WHITAKER, sample_paths(WHITAKER))
    packet = [d for d in claim.documents if d.file_name == "carrier_documents.pdf"]
    assert [(d.kind, d.first_page, d.last_page) for d in packet] == [(DocKind.POLICY, 1, 2), (DocKind.REPORT, 3, 4)]


def test_unknown_upload_offline_becomes_a_problem_not_a_crash(claude, settings, tmp_path):
    folder = sample_paths(WHITAKER)[0].parent
    copy = tmp_path / "new_estimate.pdf"
    copy.write_bytes((folder / "WHITAKER_J_HAIL.pdf").read_bytes())
    esx = tmp_path / "WHITAKER.esx"
    esx.write_bytes(b"PK\x03\x04")
    claim = read_claim(claude, settings, "CLM-NEW", [copy, esx])
    assert [d.kind for d in claim.documents] == [DocKind.OTHER, DocKind.OTHER]
    assert "No recorded response" in claim.problems[0]
    assert ".esx files are not read" in claim.problems[1]
