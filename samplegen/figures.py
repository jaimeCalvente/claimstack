"""Prices each estimate line and adds up the summary page, in Decimal."""

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

from samplegen.claims import WHITAKER, WHITAKER_TARGETS, Claim, Line

CENT = Decimal("0.01")


def dec(text: str) -> Decimal:
    return Decimal(text.replace(",", ""))


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def fmt(value: Decimal) -> str:
    return f"{value:,.2f}"


@dataclass(frozen=True)
class Priced:
    number: int
    line: Line
    quantity: Decimal
    unit_price: Decimal
    base: Decimal
    tax: Decimal
    overhead_profit: Decimal
    rcv: Decimal
    depreciation: Decimal
    acv: Decimal


@dataclass(frozen=True)
class Totals:
    line_items: Decimal
    tax: Decimal
    overhead_profit: Decimal
    rcv: Decimal
    recoverable: Decimal
    non_recoverable: Decimal
    depreciation: Decimal
    acv: Decimal
    deductible: Decimal
    deductible_pct: Decimal
    net_claim: Decimal
    net_if_recovered: Decimal
    policy_deductible: Decimal


def _price_line(claim: Claim, number: int, line: Line, unit_price: Decimal | None = None,
                overhead_profit: Decimal | None = None, depreciation: Decimal | None = None) -> Priced:
    quantity = dec(line.quantity)
    price = unit_price if unit_price is not None else dec(line.unit_price)
    base = cents(quantity * price)
    tax = cents(base * dec(line.material) * dec(claim.tax_rate))
    op = overhead_profit if overhead_profit is not None else cents((base + tax) * dec(claim.op_rate))
    rcv = base + tax + op
    if depreciation is None:
        if line.depreciation == "balance":
            depreciation = Decimal(0)
        else:
            share = dec(line.depreciation)
            depreciation = share if share >= 1 else cents(rcv * share)
    return Priced(number, line, quantity, price, base, tax, op, rcv, depreciation, rcv - depreciation)


def price_lines(claim: Claim) -> list[Priced]:
    """Only the demo claim has balancing lines: they make its totals hit the mockup's figures."""
    priced = []
    for number, line in enumerate(claim.lines, start=1):
        if line.unit_price == "balance":
            assert claim is WHITAKER
            continue
        priced.append(_price_line(claim, number, line))
    for number, line in enumerate(claim.lines, start=1):
        if line.unit_price == "balance":
            remaining = WHITAKER_TARGETS["rcv"] - sum(p.rcv for p in priced)
            base = cents(remaining / (1 + dec(claim.op_rate)))
            priced.append(_price_line(claim, number, line, unit_price=base, overhead_profit=remaining - base))
    for index, p in enumerate(priced):
        if p.line.depreciation == "balance":
            others = sum(q.depreciation for q in priced if q.line.recoverable and q is not p)
            priced[index] = _price_line(claim, p.number, p.line, unit_price=p.unit_price,
                                        overhead_profit=p.overhead_profit,
                                        depreciation=WHITAKER_TARGETS["recoverable"] - others)
    return sorted(priced, key=lambda p: p.number)


def totals(claim: Claim, priced: list[Priced]) -> Totals:
    rcv = sum((p.rcv for p in priced), Decimal("0.00"))
    recoverable = sum((p.depreciation for p in priced if p.line.recoverable), Decimal("0.00"))
    non_recoverable = sum((p.depreciation for p in priced if not p.line.recoverable), Decimal("0.00"))
    acv = rcv - recoverable - non_recoverable
    coverage_a = dec(claim.coverage["A"])
    policy_deductible = cents(coverage_a * dec(claim.wind_hail_pct) / 100)
    pct = dec(claim.estimate_deductible_pct or claim.wind_hail_pct)
    deductible = cents(coverage_a * pct / 100)
    net = acv - deductible
    return Totals(
        line_items=sum((p.base for p in priced), Decimal("0.00")),
        tax=sum((p.tax for p in priced), Decimal("0.00")),
        overhead_profit=sum((p.overhead_profit for p in priced), Decimal("0.00")),
        rcv=rcv,
        recoverable=recoverable,
        non_recoverable=non_recoverable,
        depreciation=recoverable + non_recoverable,
        acv=acv,
        deductible=deductible,
        deductible_pct=pct,
        net_claim=net,
        net_if_recovered=net + recoverable,
        policy_deductible=policy_deductible,
    )


def payment_amount(claim: Claim, amount: str) -> Decimal:
    """'balance' means the carrier paid the estimate's own net claim."""
    if amount != "balance":
        return dec(amount)
    return totals(claim, price_lines(claim)).net_claim
