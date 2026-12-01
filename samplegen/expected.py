"""The ground truth for the evaluation: what a correct reading of each sample claim gives.

Values are normalised the way the evaluation compares them: money and quantities as plain
decimals, dates as ISO dates, text as printed.
"""

from datetime import datetime
from decimal import Decimal

from samplegen.claims import CARRIER, WHITAKER, Claim
from samplegen.estimate import estimate_name
from samplegen.figures import cents, dec, payment_amount, price_lines, totals
from samplegen.letters import ENGINEER, letter_date

AREA_LOCATIONS = {"Roof": "roof", "Gutters": "all", "Front Elevation": "front", "Rear Elevation": "rear",
                  "Right Elevation": "right", "Left Elevation": "left"}
REQUIRED_KINDS = ["estimate", "policy_declarations", "report", "photo", "payment_record"]


def iso(us_date: str) -> str:
    return datetime.strptime(us_date, "%m/%d/%Y").date().isoformat()


def plain(value: Decimal) -> str:
    return str(value)


def _estimate_facts(claim: Claim) -> dict[str, str]:
    priced = price_lines(claim)
    t = totals(claim, priced)
    facts = {
        "claim_number": claim.number,
        "insured": claim.insured,
        "property_address": f"{claim.address}, {claim.city}",
        "policy_number": claim.policy_number,
        "carrier": CARRIER,
        "date_of_loss": iso(claim.date_of_loss),
        "cause_of_loss": claim.loss_type,
    }
    for p in priced:
        prefix = f"line.{p.number}"
        facts |= {
            f"{prefix}.room": p.line.area,
            f"{prefix}.category": p.line.cat,
            f"{prefix}.description": p.line.description,
            f"{prefix}.quantity": plain(p.quantity),
            f"{prefix}.unit": p.line.unit,
            f"{prefix}.unit_price": plain(p.unit_price),
            f"{prefix}.tax": plain(p.tax),
            f"{prefix}.overhead_profit": plain(p.overhead_profit),
            f"{prefix}.rcv": plain(p.rcv),
            f"{prefix}.depreciation": plain(p.depreciation),
            f"{prefix}.depreciation_type": "recoverable" if p.line.recoverable else "non_recoverable",
            f"{prefix}.acv": plain(p.acv),
        }
    facts |= {
        "summary.line_item_total": plain(t.line_items),
        "summary.tax": plain(t.tax),
        "summary.overhead_profit": plain(t.overhead_profit),
        "summary.rcv": plain(t.rcv),
        "summary.recoverable_depreciation": plain(t.recoverable),
        "summary.non_recoverable_depreciation": plain(t.non_recoverable),
        "summary.acv": plain(t.acv),
        "summary.deductible": plain(t.deductible),
        "summary.net_claim": plain(t.net_claim),
    }
    return facts


def _policy_facts(claim: Claim) -> dict[str, str]:
    t = totals(claim, price_lines(claim))
    facts = {
        "policy_number": claim.policy_number,
        "insured": claim.insured,
        "property_address": f"{claim.address}, {claim.city}",
        "period_start": iso(claim.policy_period[0]),
        "period_end": iso(claim.policy_period[1]),
        "coverage_a": plain(dec(claim.coverage["A"])),
        "coverage_b": plain(dec(claim.coverage["B"])),
        "coverage_c": plain(dec(claim.coverage["C"])),
        "coverage_d": plain(dec(claim.coverage["D"])),
        "deductible_all_peril": plain(dec(claim.deductible_all_peril)),
        "deductible_wind_hail_pct": claim.wind_hail_pct,
        "deductible_wind_hail_amount": plain(t.policy_deductible),
    }
    if claim.mortgagee:
        facts["mortgagee"] = claim.mortgagee
    return facts


def _report_facts(claim: Claim, author: str, report_date: str, findings: list[str]) -> dict[str, str]:
    facts = {"author": author, "report_date": iso(report_date), "date_of_loss": iso(claim.date_of_loss),
             "cause_of_loss": claim.loss_type.lower()}
    for number, text in enumerate(findings, start=1):
        facts[f"finding.{number}.text"] = text
    return facts


def _payment_facts(claim: Claim, payments) -> dict[str, str]:
    facts = {}
    for number, p in enumerate(payments, start=1):
        facts |= {
            f"payment.{number}.paid_on": iso(p.paid_on),
            f"payment.{number}.payer": p.payer,
            f"payment.{number}.amount": plain(payment_amount(claim, p.amount)),
            f"payment.{number}.check_number": p.check_number,
        }
    return facts


NOTES_FINDINGS = [
    "Roof: 8-12 hits per test sq, all slopes. Laminated comp.",
    "Soft metals: turtle vents and pipe jacks dented.",
    "Gutters dented front and right elevations.",
    "Front elev: 3 fiber cement boards cracked.",
    "Right elev: 12 window screens torn.",
    "Rear: fence pickets split.",
    "No interior damage found.",
]


def expected_for(claim: Claim, estimate_pages: int) -> dict:
    documents, facts = [], {}

    def add(file: str, kind: str, first: int, last: int, values: dict[str, str]) -> None:
        doc_id = f"{file}#{first}-{last}"
        documents.append({"id": doc_id, "file": file, "kind": kind, "first_page": first, "last_page": last})
        facts[doc_id] = values

    add(f"{estimate_name(claim)}.pdf", "estimate", 1, estimate_pages, _estimate_facts(claim))
    findings = [f.text for f in claim.findings]
    engineer = _report_facts(claim, ENGINEER, letter_date(claim.inspected, 6), findings)
    if claim is WHITAKER:
        add("carrier_documents.pdf", "policy_declarations", 1, 2, _policy_facts(claim))
        add("carrier_documents.pdf", "report", 3, 4, engineer)
    else:
        if claim.has_policy:
            add("declarations.pdf", "policy_declarations", 1, 2, _policy_facts(claim))
        if claim.has_engineer:
            add("engineer_report.pdf", "report", 1, 2, engineer)
    if claim.has_inspection_report:
        add("inspection_report.pdf", "report", 1, 1, _report_facts(claim, claim.estimator, claim.inspected, findings))
    if claim.has_adjuster_notes:
        notes = _report_facts(claim, claim.estimator, claim.inspected, NOTES_FINDINGS)
        notes["cause_of_loss"] = claim.loss_type
        del notes["date_of_loss"]  # the notes give the inspection date only
        add("field_notes_scan.pdf", "report", 1, 1, notes)
    if claim.check:
        add(f"check_{claim.check.check_number}_scan.pdf", "payment_record", 1, 1, _payment_facts(claim, [claim.check]))
    if claim.payments:
        add("payments.csv", "payment_record", 1, 1, _payment_facts(claim, claim.payments))
    for photo in claim.photos:
        taken = datetime.strptime(photo.taken, "%Y:%m:%d %H:%M:%S").isoformat()
        add(photo.file, "photo", 1, 1, {"location": photo.location, "component": photo.component,
                                        "damage_type": photo.damage, "lines": ",".join(map(str, photo.lines)),
                                        "taken_at": taken})

    return {
        "claim_number": claim.number,
        "documents": documents,
        "facts": facts,
        "missing": [k for k in REQUIRED_KINDS if k not in {d["kind"] for d in documents}],
        "reconciliation": _reconciliation(claim),
        "supplements": _supplements(claim),
    }


def _reconciliation(claim: Claim) -> dict:
    t = totals(claim, price_lines(claim))
    paid = sum((payment_amount(claim, p.amount) for p in claim.payments or ([claim.check] if claim.check else [])),
               Decimal(0))
    result = {"rcv": plain(t.rcv), "recoverable": plain(t.recoverable), "non_recoverable": plain(t.non_recoverable),
              "acv": plain(t.acv), "paid": plain(cents(paid))}
    if not claim.has_policy:
        return result | {"deductible": None, "amount_due": None, "still_owed": None, "blocked": True}
    due = t.acv - t.policy_deductible
    return result | {"deductible": plain(t.policy_deductible), "amount_due": plain(due),
                     "still_owed": plain(due - paid), "blocked": False}


def _supplements(claim: Claim) -> list[str]:
    priced = price_lines(claim)
    found = []
    trades = {p.line.cat for p in priced}
    if len(trades) >= 3 and all(p.overhead_profit == 0 for p in priced):
        found.append("overhead_profit")
    covered = {(p.line.component, AREA_LOCATIONS[p.line.area]) for p in priced}
    for item in [(f.component, f.location) for f in claim.findings] + [(p.component, p.location)
                                                                        for p in claim.photos if not p.lines]:
        component, location = item
        ok = any(c == component and (loc in ("all", location) or location == "all") for c, loc in covered)
        key = f"{component}/{location}"
        if not ok and key not in found:
            found.append(key)
    return found
