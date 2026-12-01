"""The figures and names a draft may use, as placeholders filled in by code.

Claude writes {{amount_outstanding}}; code puts in "4,952.25". Each placeholder knows where its
value comes from, so the guard can insist that a sentence using it cites that page.
"""

from datetime import date, datetime

from pydantic import BaseModel

from claimstack import ledger
from claimstack.models import TRUSTED, ClaimFile, DocKind
from claimstack.money import fmt, total
from claimstack.reconcile import Reconciliation
from claimstack.text import parse_date

RECONCILIATION = "reconciliation"  # the package's reconciliation table, worked out by code
DOCUMENT_INDEX = "document_index"  # the package's list of documents, made by code
PSEUDO_SOURCES = {RECONCILIATION, DOCUMENT_INDEX}


class Ref(BaseModel):
    document_id: str
    page: int = 0  # 0 for the package's own tables


class Placeholder(BaseModel):
    name: str
    value: str
    meaning: str
    sources: list[Ref]


def long_date(day: date) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def _fact_refs(claim: ClaimFile, field: str, value: str) -> list[Ref]:
    return [Ref(document_id=f.document_id, page=f.page) for f in claim.facts
            if f.field == field and f.check in TRUSTED and f.value.strip().casefold() == value.strip().casefold()]


def build(claim: ClaimFile, result: Reconciliation) -> dict[str, Placeholder]:
    found: dict[str, Placeholder] = {}

    def add(name: str, value: str | None, meaning: str, sources: list[Ref]) -> None:
        if value:
            unique = list({(r.document_id, r.page): r for r in sources}.values())
            found[name] = Placeholder(name=name, value=value, meaning=meaning, sources=unique)

    header = ledger.header(claim)
    for field, meaning in (("insured", "the insured's name"), ("property_address", "the insured property"),
                           ("policy_number", "the policy number")):
        if header[field]:
            add(field, header[field], meaning, _fact_refs(claim, field, header[field]))
    add("claim_number", claim.claim_number, "the claim number", _fact_refs(claim, "claim_number", claim.claim_number))
    if header["date_of_loss"] and (day := parse_date(header["date_of_loss"])):
        add("date_of_loss", long_date(day), "the date of loss", _fact_refs(claim, "date_of_loss",
                                                                              header["date_of_loss"]))
    if header["cause_of_loss"]:
        add("cause_of_loss", header["cause_of_loss"].lower(), "the cause of loss",
            _fact_refs(claim, "cause_of_loss", header["cause_of_loss"]))

    computed = [Ref(document_id=RECONCILIATION)]
    money = {
        "rcv_total": (result.rcv, "replacement cost value of the estimate", "rcv"),
        "recoverable_depreciation": (result.recoverable, "recoverable depreciation", "recoverable"),
        "non_recoverable_depreciation": (result.non_recoverable, "non-recoverable depreciation", "non_recoverable"),
        "acv_total": (result.acv, "actual cash value", "acv"),
        "deductible": (result.deductible, "the deductible that applies", "deductible"),
        "estimate_deductible": (result.estimate_deductible, "the deductible the estimate subtracts",
                                "estimate_deductible"),
        "amount_due": (result.amount_due, "actual cash value less the deductible", None),
        "paid_to_date": (result.paid, "payments received so far", "paid"),
        "amount_outstanding": (result.still_owed, "amount still owed now", None),
    }
    for name, (amount, meaning, source_key) in money.items():
        if amount is not None:
            refs = [Ref(document_id=s.document_id, page=s.page) for s in result.sources.get(source_key or "", [])]
            add(name, f"${fmt(amount)}", meaning, computed + refs)
    add("deductible_basis", result.deductible_basis, "how the deductible was worked out", computed)

    estimate = ledger.estimate_ids(claim)
    lines = ledger.line_items(claim, estimate[0]) if estimate else []
    for room in dict.fromkeys(line.text("room") for line in lines):
        in_room = [line for line in lines if line.text("room") == room]
        refs = [Ref(document_id=line.document_id, page=line.page) for line in in_room]
        add(f"room_rcv:{room}", f"${fmt(total(line.amount('rcv') for line in in_room))}", f"RCV of the {room} lines",
            computed + refs)
    for line in lines:
        add(f"line:{line.number}", f"line {line.number} ({line.text('description')})",
            f"estimate line {line.number}", [Ref(document_id=line.document_id, page=line.page)])
    for doc in claim.documents_of(DocKind.PHOTO):
        taken = next((f.value for f in claim.facts_of(doc.id) if f.field == "taken_at"), None)
        label = f"photo {doc.file_name}" + (f" (taken {long_date(datetime.fromisoformat(taken).date())})"
                                            if taken else "")
        add(f"photo:{doc.file_name}", label, f"the photo {doc.file_name}", [Ref(document_id=doc.id, page=1)])
    for supplement in result.supplements:
        if supplement.estimate is not None:
            add(f"supplement:{supplement.key}", f"${fmt(supplement.estimate)}",
                f"estimated value of {supplement.title}", computed)
    return found
