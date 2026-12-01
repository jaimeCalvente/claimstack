from decimal import Decimal

from claimstack.ledger import Record, Sourced
from claimstack.models import Check, ClaimFile, DocKind, Document, Fact
from claimstack.reconcile import check_line, reconcile
from tests.conftest import WHITAKER, expected
from tests.test_extract import read_and_check

D = Decimal


def f(doc_id, field, value, check=Check.VERIFIED, page=1):
    return Fact(id=f"{doc_id}/{field}", document_id=doc_id, field=field, value=value, page=page, quote="q",
                check=check)


def line(number, rcv, dep, acv, kind="recoverable", quantity="1.00", price=None, tax="0.00", op="0.00",
         category="RFG", component="roof covering", room="Roof"):
    values = {"room": room, "category": category, "quantity": quantity, "unit_price": price or rcv, "tax": tax,
              "overhead_profit": op, "rcv": rcv, "depreciation": dep, "depreciation_type": kind, "acv": acv,
              "component": component}
    return [f("est#1-2", f"line.{number}.{k}", v) for k, v in values.items()]


def small_claim(summary_rcv="1,500.00", cause="Hail", payments=(("50001", "900.00"),)) -> ClaimFile:
    docs = [Document(id="est#1-2", file_name="est", kind=DocKind.ESTIMATE, title="", first_page=1, last_page=2),
            Document(id="pol#1-1", file_name="pol", kind=DocKind.POLICY, title="", first_page=1, last_page=1),
            Document(id="pay#1-1", file_name="pay", kind=DocKind.PAYMENT, title="", first_page=1, last_page=1)]
    facts = line(1, "1,000.00", "200.00", "800.00") + line(2, "500.00", "<100.00>", "400.00", "non_recoverable")
    facts += [f("est#1-2", "cause_of_loss", cause), f("est#1-2", "summary.rcv", summary_rcv, page=2),
              f("est#1-2", "summary.acv", "1,200.00", page=2),
              f("pol#1-1", "coverage_a", "100,000.00"), f("pol#1-1", "deductible_wind_hail_pct", "1"),
              f("pol#1-1", "deductible_all_peril", "500.00")]
    for n, (check_number, amount) in enumerate(payments, start=1):
        facts += [f("pay#1-1", f"payment.{n}.amount", amount), f("pay#1-1", f"payment.{n}.check_number", check_number)]
    return ClaimFile(claim_number="C1", documents=docs, facts=facts)


def test_amount_still_owed_in_decimal():
    result = reconcile(small_claim())
    assert result.blocks == []
    assert (result.rcv, result.recoverable, result.non_recoverable, result.acv) == (D("1500.00"), D("200.00"),
                                                                                  D("100.00"), D("1200.00"))
    assert result.deductible == D("1000.00") and "1% of Coverage A" in result.deductible_basis
    assert (result.amount_due, result.paid, result.still_owed) == (D("200.00"), D("900.00"), D("-700.00"))
    assert result.warnings == ["Payments exceed the amount due by 700.00"]
    assert result.summary_matches


def test_other_perils_use_the_flat_deductible():
    assert reconcile(small_claim(cause="Water")).deductible == D("500.00")


def test_summary_that_disagrees_blocks_the_package():
    result = reconcile(small_claim(summary_rcv="1,600.00"))
    assert not result.summary_matches
    assert result.blocks == [("Totals disagree with the estimate summary on page 2: RCV 1,500.00 from the lines, "
                             "1,600.00 on the summary. Check that every line item was read")]


def test_same_check_counts_once_and_different_amounts_block():
    claim = small_claim(payments=(("50001", "900.00"), ("50001", "900.00")))
    assert reconcile(claim).paid == D("900.00")
    claim = small_claim(payments=(("50001", "900.00"), ("50001", "990.00")))
    assert any("Payment 50001 is shown with different amounts" in b for b in reconcile(claim).blocks)


def test_failed_facts_are_left_out_and_visual_ones_are_pending():
    claim = small_claim()
    claim.facts = [x.model_copy(update={"check": Check.VISUAL}) if x.field == "payment.1.amount" else x
                   for x in claim.facts]
    assert reconcile(claim).pending == ["pay#1-1/payment.1.amount"]
    claim.facts = [x.model_copy(update={"check": Check.QUOTE_NOT_FOUND}) if x.field == "payment.1.amount" else x
                   for x in claim.facts]
    assert reconcile(claim).paid == D("0.00")


def test_line_arithmetic_is_checked():
    record = Record("est", 4, {k: Sourced(v, f("est", f"line.4.{k}", v)) for k, v in {
        "quantity": "2.00", "unit_price": "10.00", "tax": "1.00", "overhead_profit": "2.00", "rcv": "24.00",
        "depreciation": "4.00", "depreciation_type": "recoverable", "acv": "19.00"}.items()})
    problems = check_line(record)
    assert "quantity times unit price plus tax and O&P is 23.00, but its RCV is 24.00" in problems[0]
    assert "RCV 24.00 less depreciation 4.00 is 20.00, but its ACV is 19.00" in problems[1]


def test_whitaker_matches_the_mockup_figures(claude, settings):
    result = reconcile(read_and_check(claude, settings, WHITAKER))
    truth = expected(WHITAKER)["reconciliation"]
    for name in ("rcv", "recoverable", "non_recoverable", "acv", "deductible", "amount_due", "paid", "still_owed"):
        assert getattr(result, name) == D(truth[name]), name
    assert result.still_owed == D("4952.25") and result.blocks == [] and result.summary_matches
    assert result.sources["rcv"][0].page == 4
