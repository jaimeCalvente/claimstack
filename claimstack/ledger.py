"""Facts back into typed records: line items, payments, policy terms, findings and photos.

Only facts that passed their check, or that wait for a reviewer on a scan, are used. A fact that
failed its check is left out; it is in the reviewer queue. Every record keeps the ids of the facts
it was built from, so any figure can be traced to a page and a quote.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from claimstack.models import TRUSTED, Check, ClaimFile, DocKind, Fact
from claimstack.money import cents, parse_amount
from claimstack.text import parse_date

USABLE = TRUSTED | {Check.VISUAL, Check.INFERRED}


@dataclass
class Sourced:
    """A value and the fact it came from."""

    value: str
    fact: Fact

    @property
    def amount(self) -> Decimal | None:
        return parse_amount(self.value)

    @property
    def pending(self) -> bool:
        return self.fact.check == Check.VISUAL


@dataclass
class Record:
    """Facts that belong together: one line item, one payment, one finding."""

    document_id: str
    number: int
    fields: dict[str, Sourced] = field(default_factory=dict)

    def text(self, name: str) -> str:
        return self.fields[name].value if name in self.fields else ""

    def amount(self, name: str) -> Decimal | None:
        return self.fields[name].amount if name in self.fields else None

    @property
    def fact_ids(self) -> list[str]:
        return [s.fact.id for s in self.fields.values()]

    @property
    def pending(self) -> list[str]:
        return [s.fact.id for s in self.fields.values() if s.pending]

    @property
    def page(self) -> int:
        return next(iter(self.fields.values())).fact.page


def usable(claim: ClaimFile, doc_id: str) -> list[Fact]:
    return [f for f in claim.facts_of(doc_id) if f.check in USABLE]


def fields_of(claim: ClaimFile, doc_id: str) -> dict[str, Sourced]:
    """Single-valued fields of a document, such as summary.rcv or coverage_a."""
    return {f.field: Sourced(f.value, f) for f in usable(claim, doc_id) if f.field.count(".") <= 1}


def records(claim: ClaimFile, doc_id: str, prefix: str) -> list[Record]:
    """Grouped fields such as line.3.rcv, payment.1.amount or finding.2.text."""
    grouped: dict[int, Record] = {}
    for f in usable(claim, doc_id):
        parts = f.field.split(".")
        if len(parts) == 3 and parts[0] == prefix:
            number = int(parts[1])
            grouped.setdefault(number, Record(doc_id, number)).fields[parts[2]] = Sourced(f.value, f)
    return [grouped[n] for n in sorted(grouped)]


def estimate_ids(claim: ClaimFile) -> list[str]:
    return [d.id for d in claim.documents_of(DocKind.ESTIMATE)]


def policy_ids(claim: ClaimFile) -> list[str]:
    return [d.id for d in claim.documents_of(DocKind.POLICY)]


def line_items(claim: ClaimFile, doc_id: str) -> list[Record]:
    return records(claim, doc_id, "line")


def payments(claim: ClaimFile) -> list[Record]:
    return [r for d in claim.documents_of(DocKind.PAYMENT) for r in records(claim, d.id, "payment")]


def findings(claim: ClaimFile) -> list[Record]:
    """Damage findings from reports whose words were checked (or wait for a reviewer)."""
    found = []
    for d in claim.documents_of(DocKind.REPORT):
        for r in records(claim, d.id, "finding"):
            if "text" in r.fields and r.text("is_damage") != "no":
                found.append(r)
    return found


def photos(claim: ClaimFile) -> list[tuple[str, dict[str, Sourced]]]:
    return [(d.id, fields_of(claim, d.id)) for d in claim.documents_of(DocKind.PHOTO)]


def first_value(claim: ClaimFile, name: str, kinds: tuple[DocKind, ...]) -> Sourced | None:
    """A header value such as insured or date_of_loss, preferring checked facts over scans."""
    candidates = [s for d in claim.documents if d.kind in kinds for f, s in fields_of(claim, d.id).items()
                  if f == name]
    candidates.sort(key=lambda s: s.pending)
    return candidates[0] if candidates else None


def header(claim: ClaimFile) -> dict[str, str | None]:
    kinds = (DocKind.ESTIMATE, DocKind.POLICY, DocKind.REPORT)
    values = {}
    for name in ("insured", "property_address", "date_of_loss", "cause_of_loss", "policy_number", "carrier"):
        found = first_value(claim, name, kinds)
        values[name] = found.value if found else None
    return values


def date_of(s: Sourced | None) -> date | None:
    return parse_date(s.value) if s else None


def percent_of(base: Decimal, pct: Decimal) -> Decimal:
    return cents(base * pct / 100)
