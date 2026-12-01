"""Supplement candidates: things the estimate seems to leave out. These are suggestions for a
reviewer, found by plain rules, never amounts the package claims on its own."""

from decimal import Decimal

from pydantic import BaseModel

from claimstack.ledger import Record, findings, photos
from claimstack.models import ClaimFile
from claimstack.money import cents

OP_RATE = Decimal("0.20")  # 10% overhead and 10% profit
MIN_TRADES_FOR_OP = 3


class Supplement(BaseModel):
    key: str  # "overhead_profit" or "<component>/<location>"
    title: str
    reason: str
    sources: list[str]  # fact ids
    estimate: Decimal | None = None


def location_of(room: str) -> str:
    room = room.lower()
    for word in ("front", "rear", "left", "right"):
        if word in room:
            return word
    if "roof" in room:
        return "roof"
    if "gutter" in room:
        return "all"
    return "interior"


def covered(component: str, location: str, lines: list[Record]) -> bool:
    for line in lines:
        if line.text("component") != component:
            continue
        line_location = location_of(line.text("room"))
        if location == "all" or line_location in ("all", location):
            return True
    return False


def overhead_profit(lines: list[Record], base: Decimal, tax: Decimal) -> Supplement | None:
    trades = sorted({line.text("category") for line in lines if line.text("category")})
    has_op = any((line.amount("overhead_profit") or 0) > 0 for line in lines)
    if len(trades) < MIN_TRADES_FOR_OP or has_op:
        return None
    return Supplement(
        key="overhead_profit",
        title="Overhead and profit",
        reason=f"The estimate has {len(trades)} trades ({', '.join(trades)}) but no overhead and profit.",
        sources=[line.fields["overhead_profit"].fact.id for line in lines if "overhead_profit" in line.fields][:1],
        estimate=cents((base + tax) * OP_RATE),
    )


def candidates(claim: ClaimFile, lines: list[Record], base: Decimal, tax: Decimal) -> list[Supplement]:
    found: dict[str, Supplement] = {}
    op = overhead_profit(lines, base, tax)
    if op:
        found[op.key] = op
    for finding in findings(claim):
        component, location = finding.text("component"), finding.text("location")
        key = f"{component}/{location}"
        if component and component not in ("other", "interior") and not covered(component, location, lines):
            text = finding.fields["text"]
            found.setdefault(key, Supplement(key=key, title=f"{component.capitalize()}, {location}",
                                             reason=f"A report finds: {text.value}", sources=[]))
            found[key].sources.append(text.fact.id)
    for doc_id, fields in photos(claim):
        linked = "lines" in fields and fields["lines"].value
        if "component" not in fields or linked:
            continue
        component, location = fields["component"].value, fields["location"].value
        if component in ("other", "interior") or covered(component, location, lines):
            continue
        key = f"{component}/{location}"
        caption = fields["caption"].value if "caption" in fields else doc_id
        found.setdefault(key, Supplement(key=key, title=f"{component.capitalize()}, {location}",
                                         reason=f"A photo shows damage that no estimate line covers: {caption}",
                                         sources=[]))
        found[key].sources.append(fields["component"].fact.id)
    return list(found.values())
