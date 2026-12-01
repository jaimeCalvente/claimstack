"""Reconciliation in plain Python with Decimal: never the model.

RCV is the sum of the line items, and must equal the estimate's own summary page. ACV is RCV less
depreciation. The deductible comes from the policy (a wind or hail percentage is taken of the
Coverage A limit). The amount still owed is what is due after the deductible, less payments.
Anything that disagrees blocks the package with a reason a person can act on.
"""

from decimal import Decimal

from pydantic import BaseModel

from claimstack import ledger
from claimstack.ledger import Record, Sourced
from claimstack.models import ClaimFile
from claimstack.money import ZERO, cents, fmt, total
from claimstack.supplements import Supplement, candidates

WIND_HAIL = ("hail", "wind")
LINE_MONEY = ("tax", "overhead_profit", "rcv", "depreciation", "acv")
LABELS = {"line_item_total": "line item total", "tax": "tax", "overhead_profit": "O&P", "rcv": "RCV",
          "recoverable_depreciation": "recoverable depreciation",
          "non_recoverable_depreciation": "non-recoverable depreciation", "acv": "ACV"}


class Source(BaseModel):
    fact_id: str
    document_id: str
    page: int


class CrossCheck(BaseModel):
    name: str
    computed: Decimal
    stated: Decimal
    source: Source
    ok: bool


class Reconciliation(BaseModel):
    rcv: Decimal | None = None
    recoverable: Decimal | None = None
    non_recoverable: Decimal | None = None
    acv: Decimal | None = None
    deductible: Decimal | None = None
    deductible_basis: str = ""
    estimate_deductible: Decimal | None = None  # what the estimate itself deducts, if it shows one
    amount_due: Decimal | None = None
    paid: Decimal | None = None
    still_owed: Decimal | None = None
    line_count: int = 0
    checks: list[CrossCheck] = []
    blocks: list[str] = []
    warnings: list[str] = []
    pending: list[str] = []  # fact ids the figures use that still wait for a reviewer
    sources: dict[str, list[Source]] = {}
    supplements: list[Supplement] = []

    @property
    def summary_matches(self) -> bool:
        return bool(self.checks) and all(c.ok for c in self.checks)


def source(s: Sourced) -> Source:
    return Source(fact_id=s.fact.id, document_id=s.fact.document_id, page=s.fact.page)


def check_line(line: Record) -> list[str]:
    """A line's own arithmetic: quantity x unit price + tax + O&P = RCV, and RCV - depreciation = ACV."""
    missing = [name for name in (*LINE_MONEY, "depreciation_type") if name not in line.fields]
    if missing:
        return [f"Line {line.number} (page {line.page}): {', '.join(missing)} could not be read"]
    problems = []
    rcv, dep, acv = line.amount("rcv"), line.amount("depreciation"), line.amount("acv")
    quantity, price = line.amount("quantity"), line.amount("unit_price")
    if quantity is not None and price is not None:
        expected = cents(quantity * price) + line.amount("tax") + line.amount("overhead_profit")
        if expected != rcv:
            problems.append(f"Line {line.number} (page {line.page}): quantity times unit price plus tax and O&P "
                            f"is {fmt(expected)}, but its RCV is {fmt(rcv)}")
    if rcv - dep != acv:
        problems.append(f"Line {line.number} (page {line.page}): RCV {fmt(rcv)} less depreciation {fmt(dep)} is "
                        f"{fmt(rcv - dep)}, but its ACV is {fmt(acv)}")
    return problems


def cross_check(name: str, computed: Decimal, stated: Sourced | None, result: Reconciliation) -> None:
    if stated is not None and stated.amount is not None:
        result.checks.append(CrossCheck(name=name, computed=computed, stated=stated.amount, source=source(stated),
                                        ok=computed == stated.amount))


def totals_block(checks: list[CrossCheck]) -> str | None:
    failed = [c for c in checks if not c.ok]
    if not failed:
        return None
    details = "; ".join(f"{LABELS[c.name]} {fmt(c.computed)} from the lines, {fmt(c.stated)} on the summary"
                        for c in failed)
    return (f"Totals disagree with the estimate summary on page {failed[0].source.page}: {details}. "
            "Check that every line item was read")


def estimate_totals(claim: ClaimFile, result: Reconciliation) -> tuple[Decimal, Decimal]:
    """Fills in RCV, depreciation and ACV, and returns the pre-tax line total and the tax for O&P rules."""
    estimates = ledger.estimate_ids(claim)
    if not estimates:
        result.blocks.append("There is no estimate in the claim file")
        return ZERO, ZERO
    if len(estimates) > 1:
        result.blocks.append("There is more than one estimate; a reviewer must choose the one the package uses")
    doc_id = estimates[0]
    lines = ledger.line_items(claim, doc_id)
    result.line_count = len(lines)
    numbers = {line.number for line in lines}
    if gaps := sorted(set(range(1, max(numbers, default=0) + 1)) - numbers):
        result.warnings.append(f"Line numbers {', '.join(map(str, gaps))} were not read; a line may be missing")
    for line in lines:
        result.blocks += check_line(line)
        result.pending += line.pending
    lines = [line for line in lines if all(name in line.fields for name in LINE_MONEY)]
    rcv = total(line.amount("rcv") for line in lines)
    tax = total(line.amount("tax") for line in lines)
    op = total(line.amount("overhead_profit") for line in lines)
    recoverable = total(line.amount("depreciation") for line in lines
                        if line.text("depreciation_type") == "recoverable")
    non_recoverable = total(line.amount("depreciation") for line in lines
                            if line.text("depreciation_type") == "non_recoverable")
    result.rcv, result.recoverable, result.non_recoverable = rcv, recoverable, non_recoverable
    result.acv = rcv - recoverable - non_recoverable

    summary = {name.removeprefix("summary."): s for name, s in ledger.fields_of(claim, doc_id).items()
               if name.startswith("summary.")}
    if "rcv" not in summary:
        result.blocks.append("The estimate has no summary totals to check the line items against")
    result.pending += [s.fact.id for s in summary.values() if s.pending]
    base = rcv - tax - op
    for name, computed in (("line_item_total", base), ("tax", tax), ("overhead_profit", op), ("rcv", rcv),
                           ("recoverable_depreciation", recoverable), ("non_recoverable_depreciation", non_recoverable),
                           ("acv", result.acv)):
        cross_check(name, computed, summary.get(name), result)
    if block := totals_block(result.checks):
        result.blocks.append(block)
    for name in ("rcv", "recoverable_depreciation", "non_recoverable_depreciation", "acv"):
        if name in summary:
            result.sources[name.removesuffix("_depreciation")] = [source(summary[name])]
    result.supplements = candidates(claim, lines, base, tax)
    stated_deductible = summary.get("deductible")
    if stated_deductible is not None:
        result.estimate_deductible = stated_deductible.amount
        result.sources["estimate_deductible"] = [source(stated_deductible)]
    return base, tax


def cause_of_loss(claim: ClaimFile) -> str:
    found = ledger.first_value(claim, "cause_of_loss", (ledger.DocKind.ESTIMATE, ledger.DocKind.REPORT))
    return found.value.lower() if found else ""


def policy_deductible(claim: ClaimFile, result: Reconciliation) -> Sourced | None:
    """Fills in the deductible and its basis, and returns the Coverage A limit."""
    policies = ledger.policy_ids(claim)
    if not policies:
        result.blocks.append("There are no policy declarations in the claim file, so the deductible and the "
                             "coverage limits are unknown")
        return None
    terms = ledger.fields_of(claim, policies[0])
    result.pending += [s.fact.id for s in terms.values() if s.pending]
    coverage_a = terms.get("coverage_a")
    if coverage_a is None or coverage_a.amount is None:
        result.blocks.append("The Coverage A limit could not be read from the declarations")
        return None
    pct, all_peril = terms.get("deductible_wind_hail_pct"), terms.get("deductible_all_peril")
    if any(word in cause_of_loss(claim) for word in WIND_HAIL) and pct and pct.amount is not None:
        result.deductible = ledger.percent_of(coverage_a.amount, pct.amount)
        result.deductible_basis = (f"{pct.amount}% of Coverage A ({fmt(coverage_a.amount)}), windstorm or hail "
                                   "deductible")
        result.sources["deductible"] = [source(pct), source(coverage_a)]
        printed = terms.get("deductible_wind_hail_amount")
        if printed and printed.amount != result.deductible:
            result.warnings.append(f"The declarations print the wind and hail deductible as {fmt(printed.amount)}, "
                                   f"but {result.deductible_basis} is {fmt(result.deductible)}")
    elif all_peril and all_peril.amount is not None:
        result.deductible = all_peril.amount
        result.deductible_basis = "all other perils deductible"
        result.sources["deductible"] = [source(all_peril)]
    else:
        result.blocks.append("The deductible could not be read from the declarations")
    return coverage_a


def paid_to_date(claim: ClaimFile, result: Reconciliation) -> None:
    """Each payment counts once, even when both a check scan and the ledger show it."""
    groups: dict[str, list[Record]] = {}
    for payment in ledger.payments(claim):
        if payment.amount("amount") is None:
            continue
        key = payment.text("check_number") or payment.text("reference") or f"{payment.document_id}:{payment.number}"
        groups.setdefault(key, []).append(payment)
    paid, sources = ZERO, []
    for key, group in groups.items():
        amounts = {p.amount("amount") for p in group}
        if len(amounts) > 1:
            shown = ", ".join(f"{p.document_id} says {fmt(p.amount('amount'))}" for p in group)
            result.blocks.append(f"Payment {key} is shown with different amounts: {shown}")
        # A record checked against a text layer before one a reviewer confirmed, and both before a scan.
        best = min(group, key=lambda p: (bool(p.pending), any(s.fact.method == "reviewer"
                                                              for s in p.fields.values())))
        paid += best.amount("amount")
        sources.append(source(best.fields["amount"]))
        result.pending += best.pending
    result.paid = paid
    result.sources["paid"] = sources


def reconcile(claim: ClaimFile) -> Reconciliation:
    result = Reconciliation()
    estimate_totals(claim, result)
    coverage_a = policy_deductible(claim, result)
    paid_to_date(claim, result)
    if result.acv is not None and result.deductible is not None:
        result.amount_due = max(result.acv - result.deductible, ZERO)
        result.still_owed = result.amount_due - result.paid
        if result.still_owed < 0:
            result.warnings.append(f"Payments exceed the amount due by {fmt(-result.still_owed)}")
        stated = result.estimate_deductible
        if stated is not None and stated != result.deductible:
            page = result.sources["estimate_deductible"][0].page
            result.warnings.append(f"The estimate deducts {fmt(stated)} (page {page}), but the policy deductible "
                                   f"is {fmt(result.deductible)} ({result.deductible_basis})")
        if coverage_a and result.rcv - result.deductible > coverage_a.amount:
            result.blocks.append(f"The claim, {fmt(result.rcv - result.deductible)} after the deductible, is more "
                                 f"than the Coverage A limit of {fmt(coverage_a.amount)}")
    result.pending = sorted(set(result.pending))
    return result
