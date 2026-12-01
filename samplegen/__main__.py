"""Write the sample claims, the reference folder and the expected results.

    uv run python -m samplegen
"""

import csv
import io
import json
from pathlib import Path

from samplegen.claims import CLAIMS, WHITAKER, WHITAKER_TARGETS, Claim
from samplegen.estimate import estimate_name, page_count, write_estimate
from samplegen.expected import expected_for
from samplegen.figures import fmt, payment_amount, price_lines, totals
from samplegen.letters import (
    write_carrier_packet,
    write_declarations,
    write_engineer_letter,
    write_inspection_report,
    write_reference,
)
from samplegen.photos import write_photo
from samplegen.scans import write_adjuster_notes, write_check_scan

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
EXPECTED = ROOT / "evaluation" / "expected"


def payments_csv(claim: Claim) -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["date", "payer", "payee", "amount", "reference", "check_number", "memo"])
    for p in claim.payments:
        writer.writerow([p.paid_on, p.payer, p.payee, fmt(payment_amount(claim, p.amount)), p.reference,
                         p.check_number, p.memo])
    return out.getvalue()


def write_claim(claim: Claim, folder: Path) -> list[str]:
    folder.mkdir(parents=True, exist_ok=True)
    written = []

    def done(name: str) -> Path:
        written.append(name)
        return folder / name

    write_estimate(claim, done(f"{estimate_name(claim)}.pdf"))
    if claim.has_policy and claim.has_engineer and claim is WHITAKER:
        write_carrier_packet(claim, done("carrier_documents.pdf"))
    else:
        if claim.has_policy:
            write_declarations(claim, done("declarations.pdf"))
        if claim.has_engineer:
            write_engineer_letter(claim, done("engineer_report.pdf"))
    if claim.has_inspection_report:
        write_inspection_report(claim, done("inspection_report.pdf"))
    if claim.has_adjuster_notes:
        write_adjuster_notes(claim, done("field_notes_scan.pdf"))
    if claim.check:
        write_check_scan(claim, done(f"check_{claim.check.check_number}_scan.pdf"))
    if claim.payments:
        done("payments.csv").write_text(payments_csv(claim), encoding="utf-8", newline="\n")
    for photo in claim.photos:
        write_photo(photo, done(photo.file))
    return written


def check_demo_figures() -> None:
    t = totals(WHITAKER, price_lines(WHITAKER))
    assert t.rcv == WHITAKER_TARGETS["rcv"], t.rcv
    assert t.recoverable == WHITAKER_TARGETS["recoverable"], t.recoverable
    assert t.non_recoverable == WHITAKER_TARGETS["non_recoverable"], t.non_recoverable
    assert t.acv == WHITAKER_TARGETS["acv"], t.acv


def main() -> None:
    check_demo_figures()
    EXPECTED.mkdir(parents=True, exist_ok=True)
    for claim in CLAIMS:
        files = write_claim(claim, SAMPLES / "claims" / claim.number)
        expected = expected_for(claim, page_count(claim))
        (EXPECTED / f"{claim.number}.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8",
                                                       newline="\n")
        print(f"{claim.number}: {', '.join(files)}")
    reference = write_reference(_folder(SAMPLES / "reference"))
    print(f"reference: {', '.join(p.name for p in reference)}")


def _folder(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


if __name__ == "__main__":
    main()
