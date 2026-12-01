from claimstack.models import Check
from claimstack.pipeline import Services, run
from claimstack.store import Store
from tests.conftest import WHITAKER, sample_paths


def test_claim_file_round_trips_through_sqlite(settings, claude, tmp_path):
    claim, result, state = run(Services(settings=settings, claude=claude), WHITAKER, sample_paths(WHITAKER))
    store = Store(tmp_path / "claimstack.db")
    store.save_claim(claim, sample_paths(WHITAKER)[0].parent, result, state, "tester", "import")
    loaded = store.load_claim(WHITAKER)
    assert loaded == claim
    assert store.claim(WHITAKER)["status"] == "needs_review"
    assert store.claim(WHITAKER)["insured"] == "Jordan Whitaker"
    assert store.reconciliation(WHITAKER).still_owed == result.still_owed


def test_line_items_and_payments_are_derived_for_other_readers(settings, claude, tmp_path):
    claim, result, state = run(Services(settings=settings, claude=claude), WHITAKER, sample_paths(WHITAKER))
    store = Store(tmp_path / "claimstack.db")
    store.save_claim(claim, sample_paths(WHITAKER)[0].parent, result, state, "tester", "import")
    lines = store.line_items(WHITAKER)
    assert len(lines) == 17 and lines[16]["depreciation_type"] == "non_recoverable"
    assert {p["check_number"] for p in store.payments(WHITAKER)} == {"50214"}


def test_fact_updates_are_audited(settings, claude, tmp_path):
    claim, result, state = run(Services(settings=settings, claude=claude), WHITAKER, sample_paths(WHITAKER))
    store = Store(tmp_path / "claimstack.db")
    store.save_claim(claim, sample_paths(WHITAKER)[0].parent, result, state, "tester", "import")
    claim.facts[0] = claim.facts[0].model_copy(update={"check": Check.CONFIRMED})
    store.update_facts(claim, result, "needs_review", "Ana Moreno", "fact_confirm", claim.facts[0].id)
    assert store.load_claim(WHITAKER).facts[0].check == Check.CONFIRMED
    assert [e["action"] for e in store.audit_log(WHITAKER)] == ["import", "fact_confirm"]
    assert store.audit_log(WHITAKER)[1]["actor"] == "Ana Moreno"
