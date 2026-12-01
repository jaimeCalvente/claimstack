from datetime import datetime
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from claimstack.draft import DraftBlocked, draft_package, edit_section
from claimstack.guard import check_sentence, claim_numbers, fill, unsupported_figures
from claimstack.models import ClaimFile
from claimstack.package import Approval, PackageNotReady, build_package
from claimstack.placeholders import Ref, build
from claimstack.reconcile import reconcile
from claimstack.review import confirm, correct
from claimstack.settings import ROOT
from tests.conftest import BENTON, CASTILLO, WHITAKER
from tests.test_extract import read_and_check

EST = "WHITAKER_J_HAIL.pdf#1-4"
RECON = Ref(document_id="reconciliation")


@pytest.fixture
def whitaker(claude, settings) -> ClaimFile:
    claim = read_and_check(claude, settings, WHITAKER)
    for fact in claim.needs_review():
        confirm(claim, fact.id, "Ana Moreno")
    return claim


@pytest.fixture
def castillo(claude, settings) -> ClaimFile:
    claim = read_and_check(claude, settings, CASTILLO)
    correct(claim, "engineer_report.pdf#1-2/finding.2.text", "Ana Moreno",
            "The rear elevation gutter has pulled away from the fascia and two downspout sections are detached.")
    correct(claim, "declarations.pdf#1-2/coverage_b", "Ana Moreno", "32,000.00")
    return claim


def guard(claim, text, sources, factual=True):
    values = build(claim, reconcile(claim))
    return check_sentence(text, factual, sources, claim, values, claim_numbers(claim, values))


def test_placeholders_carry_values_and_sources(whitaker):
    values = build(whitaker, reconcile(whitaker))
    assert values["amount_outstanding"].value == "$4,952.25"
    assert values["date_of_loss"].value == "September 3, 2026"
    assert Ref(document_id=EST, page=4) in values["rcv_total"].sources
    assert fill("Still owed: {{amount_outstanding}}.", values) == "Still owed: $4,952.25."


def test_guard_accepts_a_cited_sentence_with_placeholders(whitaker):
    assert guard(whitaker, "The RCV is {{rcv_total}}.", [Ref(document_id=EST, page=4)]) == []


@pytest.mark.parametrize(("text", "sources", "factual", "problem"), [
    ("We are owed $5,200.", [RECON], True, "contains the figure 5200, which is not in the claim file"),
    ("Owed: {{amount_unpaid}}.", [RECON], True, "uses {{amount_unpaid}}, which the claim file does not have"),
    ("The roof was hit by hail.", [], True, "states a fact without citing a page"),
    ("The roof was hit by hail.", [Ref(document_id=EST, page=9)], True,
     "cites page 9 of WHITAKER_J_HAIL.pdf#1-4, which does not exist"),
    ("The RCV is {{rcv_total}}.", [Ref(document_id=EST, page=1)], True,
     "uses {{rcv_total}} without citing where it comes from"),
    ("Thank you for the {{amount_outstanding}}.", [], False,
     "is marked as not factual but contains a figure or placeholder"),
])
def test_guard_rejects(whitaker, text, sources, factual, problem):
    assert problem in guard(whitaker, text, sources, factual)


def test_whitaker_draft_passes_and_has_no_unsupported_figures(claude, settings, whitaker):
    result = reconcile(whitaker)
    sections = draft_package(claude, settings, whitaker, result)
    assert [s.kind for s in sections] == ["damage_summary", "reconciliation", "cover_letter", "photo_log",
                                          "missing_documents"]
    assert all(s.passed for s in sections)
    known = claim_numbers(whitaker, build(whitaker, result))
    assert all(unsupported_figures(s.text, known) == set() for s in sections)
    assert "$4,952.25 is still owed" in sections[2].text
    assert "Amount still owed now: $4,952.25." in sections[1].text


def test_invented_figure_rejects_the_castillo_cover_letter(claude, settings, castillo):
    sections = {s.kind: s for s in draft_package(claude, settings, castillo, reconcile(castillo))}
    assert not sections["cover_letter"].passed
    assert "contains the figure 5200" in sections["cover_letter"].problems[0]
    assert all(sections[k].passed for k in ("damage_summary", "photo_log", "missing_documents"))
    assert Decimal(5200) in unsupported_figures(sections["cover_letter"].text, set())


def test_drafting_waits_for_the_reviewer_and_for_blocks(claude, settings):
    whitaker = read_and_check(claude, settings, WHITAKER)
    with pytest.raises(DraftBlocked, match="wait for a reviewer"):
        draft_package(claude, settings, whitaker, reconcile(whitaker))
    benton = read_and_check(claude, settings, BENTON)
    for fact in benton.needs_review():
        confirm(benton, fact.id, "Ana Moreno")
    with pytest.raises(DraftBlocked, match="no policy declarations"):
        draft_package(claude, settings, benton, reconcile(benton))


def test_package_needs_every_section_approved(claude, settings, whitaker):
    result = reconcile(whitaker)
    sections = draft_package(claude, settings, whitaker, result)
    folder = ROOT / "samples" / "claims" / WHITAKER
    approvals = {s.kind: Approval(reviewer="Ana Moreno", at=datetime(2026, 11, 30, 10, 0)) for s in sections}
    with pytest.raises(PackageNotReady, match="Photo log"):
        build_package(whitaker, result, sections, {k: v for k, v in approvals.items() if k != "photo_log"}, folder)
    pdf = build_package(whitaker, result, sections, approvals, folder)
    text = "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)
    assert "Amount still owed now 4,952.25" in text
    assert "approved by Ana Moreno on November 30, 2026" in text
    assert "carrier_documents.pdf" in text


def test_rejected_section_cannot_be_packaged(claude, settings, castillo):
    result = reconcile(castillo)
    sections = draft_package(claude, settings, castillo, result)
    approvals = {s.kind: Approval(reviewer="Ana Moreno", at=datetime(2026, 11, 30)) for s in sections}
    with pytest.raises(PackageNotReady, match="Cover letter"):
        build_package(castillo, result, sections, approvals, ROOT / "samples" / "claims" / CASTILLO)


def test_reviewer_edits_go_through_the_guard_again(claude, settings, castillo):
    result = reconcile(castillo)
    sections = {s.kind: s for s in draft_package(claude, settings, castillo, result)}
    letter = sections["cover_letter"]
    texts = [[s.template for s in paragraph] for paragraph in letter.paragraphs]
    bad = next((i, j) for i, p in enumerate(texts) for j, t in enumerate(p) if "5,200" in t)
    texts[bad[0]][bad[1]] = "The rear gutter and the skylight flashing found by the engineer are not in the estimate."
    fixed = edit_section(letter, texts, castillo, result)
    assert fixed.passed and "$3,200.00 is still owed" in fixed.text
    texts[bad[0]][bad[1]] = "They would add about $7,000."
    assert "contains the figure 7000" in edit_section(letter, texts, castillo, result).problems[0]
    with pytest.raises(ValueError, match="written by code"):
        edit_section(sections["reconciliation"], [], castillo, result)
    with pytest.raises(ValueError, match="same paragraphs"):
        edit_section(letter, texts[:1], castillo, result)
