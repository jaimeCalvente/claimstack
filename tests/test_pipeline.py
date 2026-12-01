from decimal import Decimal

import pytest

from claimstack.models import Check
from claimstack.pipeline import Services, run, status
from claimstack.reconcile import reconcile
from claimstack.review import ReviewError, confirm, correct, reject
from tests.conftest import BENTON, CASTILLO, WHITAKER, sample_paths


@pytest.fixture
def services(settings, claude):
    return Services(settings=settings, claude=claude)


def test_statuses_of_the_sample_claims(services):
    assert run(services, WHITAKER, sample_paths(WHITAKER))[2] == "needs_review"
    assert run(services, CASTILLO, sample_paths(CASTILLO))[2] == "needs_review"
    _claim, result, state = run(services, BENTON, sample_paths(BENTON))
    assert state == "needs_review" and len(result.blocks) == 2


def test_whitaker_is_reconciled_once_the_scans_are_confirmed(services):
    claim, result, _ = run(services, WHITAKER, sample_paths(WHITAKER))
    for fact in claim.needs_review():
        confirm(claim, fact.id, "A. Moreno")
    result = reconcile(claim)
    assert status(claim, result) == "reconciled"
    assert result.still_owed == Decimal("4952.25")


def test_castillo_review_brings_back_the_rear_gutter_supplement(services):
    claim, result, _ = run(services, CASTILLO, sample_paths(CASTILLO))
    assert [s.key for s in result.supplements] == ["overhead_profit", "skylight/roof"]
    assert "The estimate deducts 6,400.00 (page 3)" in result.warnings[0]
    correct(claim, "engineer_report.pdf#1-2/finding.2.text", "A. Moreno",
            "The rear elevation gutter has pulled away from the fascia and two downspout sections are detached.")
    correct(claim, "declarations.pdf#1-2/coverage_b", "A. Moreno", "32,000.00")
    result = reconcile(claim)
    assert status(claim, result) == "reconciled"
    assert [s.key for s in result.supplements] == ["overhead_profit", "gutters/rear", "skylight/roof"]
    assert result.still_owed == Decimal("3200.00")
    assert result.supplements[0].estimate == Decimal("3080.74")


def test_rejected_facts_leave_the_queue_and_the_figures(services):
    claim, _, _ = run(services, BENTON, sample_paths(BENTON))
    for fact in claim.needs_review():
        reject(claim, fact.id, "A. Moreno", "check is for a different claim")
    assert claim.needs_review() == []
    assert reconcile(claim).paid == Decimal("0.00")
    assert {f.check for f in claim.facts if f.document_id.startswith("check_")} == {Check.REJECTED}


def test_review_errors(services):
    claim, _, _ = run(services, BENTON, sample_paths(BENTON))
    with pytest.raises(ReviewError):
        confirm(claim, "nope", "A. Moreno")
    with pytest.raises(ReviewError):
        correct(claim, claim.needs_review()[0].id, "A. Moreno", " ")
