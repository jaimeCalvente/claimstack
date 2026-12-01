import csv
import json

from PIL import Image
from pypdf import PdfReader

from samplegen.__main__ import EXPECTED, SAMPLES, write_claim
from samplegen.claims import BENTON, CLAIMS, WHITAKER


def page_text(path, page=0):
    return PdfReader(path).pages[page].extract_text() or ""


def test_demo_estimate_has_the_mockup_figures(tmp_path):
    write_claim(WHITAKER, tmp_path)
    summary = page_text(tmp_path / "WHITAKER_J_HAIL.pdf", -1)
    for figure in ("48,312.40", "(8,420.15)", "<1,450.00>", "38,442.25", "(3,850.00)", "34,592.25"):
        assert figure in summary


def test_scans_have_no_text_layer(tmp_path):
    write_claim(WHITAKER, tmp_path)
    assert page_text(tmp_path / "check_50214_scan.pdf").strip() == ""
    assert page_text(tmp_path / "field_notes_scan.pdf").strip() == ""
    assert "Windstorm or hail deductible" in page_text(tmp_path / "carrier_documents.pdf")


def test_payments_csv_and_photo_dates(tmp_path):
    write_claim(WHITAKER, tmp_path)
    rows = list(csv.DictReader((tmp_path / "payments.csv").open(encoding="utf-8")))
    assert rows == [{"date": "09/26/2026", "payer": "Lone Prairie Mutual",
                     "payee": "Jordan Whitaker and Northside Home Lending", "amount": "29,640.00",
                     "reference": "CLM-26-0871-P1", "check_number": "50214", "memo": "ACV payment, dwelling"}]
    exif = Image.open(tmp_path / "IMG_0412.jpg").getexif().get_ifd(0x8769)
    assert exif[0x9003] == "2026:09:12 10:14:03"


def test_committed_samples_and_expected_results_exist():
    for claim in CLAIMS:
        expected = json.loads((EXPECTED / f"{claim.number}.json").read_text(encoding="utf-8"))
        for document in expected["documents"]:
            assert (SAMPLES / "claims" / claim.number / document["file"]).exists()
    benton = json.loads((EXPECTED / f"{BENTON.number}.json").read_text(encoding="utf-8"))
    assert benton["missing"] == ["policy_declarations"]
    assert benton["reconciliation"]["blocked"] is True
