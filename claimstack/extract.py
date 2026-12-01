"""Extraction: Claude reads one logical document and returns values with page and quote.

The values become Facts marked "unchecked"; verify.py decides what they are worth. Page numbers
Claude gives are counted from the first page it was shown, so they are shifted back to pages of
the original file here.
"""

from pathlib import Path

from pydantic import BaseModel

from claimstack import csvdocs, photos
from claimstack.calls import call_for, image_block, pdf_block, text_block
from claimstack.extract_schemas import (
    EstimateExtraction,
    PaymentExtraction,
    PhotoExtraction,
    PolicyExtraction,
    Quoted,
    ReportExtraction,
)
from claimstack.models import Check, ClaimFile, DocKind, Document, Fact
from claimstack.pdftext import pdf_pages
from claimstack.ports import Claude, ClaudeError
from claimstack.settings import Settings

SYSTEM = """\
You read documents from a US property insurance claim and copy out facts with their sources.

For every value give the page it is printed on and a quote: the exact words from that page that show the value, \
copied character for character, including the label next to it when there is one. Keep a quote to one line or \
one table row. Never work out, round or correct a value; copy it as printed. If a value is not in the document, \
use null. Write dates as YYYY-MM-DD and amounts as printed, without the dollar sign."""

INSTRUCTIONS = {
    DocKind.ESTIMATE: "This is a repair estimate. Copy the header, every line item and the summary page totals.",
    DocKind.POLICY: "These are the declarations pages of a homeowners policy.",
    DocKind.REPORT: "This is a report or field notes about the damage. List each observation of damage as a finding.",
    DocKind.PAYMENT: "This is a payment record. List each payment it shows; a check shows one.",
}
SCHEMAS: dict[DocKind, type[BaseModel]] = {
    DocKind.ESTIMATE: EstimateExtraction,
    DocKind.POLICY: PolicyExtraction,
    DocKind.REPORT: ReportExtraction,
    DocKind.PAYMENT: PaymentExtraction,
}
LINE_COLUMNS = ("category", "description", "quantity", "unit", "unit_price", "tax", "overhead_profit", "rcv",
                "depreciation", "acv")


def fact(doc: Document, field: str, value: str, page: int, quote: str, check: Check = Check.UNCHECKED,
         method: str = "") -> Fact:
    return Fact(id=f"{doc.id}/{field}", document_id=doc.id, field=field, value=value, page=page, quote=quote,
                check=check, method=method)


def _quoted(doc: Document, field: str, q: Quoted | None, offset: int) -> list[Fact]:
    return [fact(doc, field, q.value, q.page + offset, q.quote)] if q else []


def estimate_facts(doc: Document, result: EstimateExtraction, offset: int) -> list[Fact]:
    facts = []
    for name in ("claim_number", "insured", "property_address", "policy_number", "carrier", "date_of_loss",
                 "cause_of_loss"):
        facts += _quoted(doc, name, getattr(result, name), offset)
    for line in result.lines:
        prefix, page = f"line.{line.number}", line.page + offset
        facts.append(fact(doc, f"{prefix}.room", line.room, page, line.room))
        facts += [fact(doc, f"{prefix}.{col}", getattr(line, col), page, line.quote) for col in LINE_COLUMNS]
        facts.append(fact(doc, f"{prefix}.depreciation_type", line.depreciation_type, page, line.quote))
        facts.append(fact(doc, f"{prefix}.component", line.component, page, "", Check.INFERRED))
    for name, q in result.summary:
        facts += _quoted(doc, f"summary.{name}", q, offset)
    return facts


def policy_facts(doc: Document, result: PolicyExtraction, offset: int) -> list[Fact]:
    return [f for name, q in result for f in _quoted(doc, name, q, offset)]


def report_facts(doc: Document, result: ReportExtraction, offset: int) -> list[Fact]:
    facts = [f for name in ("author", "report_date", "date_of_loss", "cause_of_loss")
             for f in _quoted(doc, name, getattr(result, name), offset)]
    for number, finding in enumerate(result.findings, start=1):
        page = finding.page + offset
        facts.append(fact(doc, f"finding.{number}.text", finding.text, page, finding.quote))
        facts.append(fact(doc, f"finding.{number}.component", finding.component, page, "", Check.INFERRED))
        facts.append(fact(doc, f"finding.{number}.location", finding.location, page, "", Check.INFERRED))
        facts.append(fact(doc, f"finding.{number}.is_damage", "yes" if finding.is_damage else "no", page, "",
                          Check.INFERRED))
    return facts


def payment_facts(doc: Document, result: PaymentExtraction, offset: int) -> list[Fact]:
    return [f for number, item in enumerate(result.payments, start=1) for name, q in item
            for f in _quoted(doc, f"payment.{number}.{name}", q, offset)]


CONVERTERS = {DocKind.ESTIMATE: estimate_facts, DocKind.POLICY: policy_facts, DocKind.REPORT: report_facts,
              DocKind.PAYMENT: payment_facts}


def estimate_lines_text(claim: ClaimFile) -> str:
    """The estimate's lines as a short list, so Claude can tie a photo to line numbers."""
    rows = {}
    for f in claim.facts:
        parts = f.field.split(".")
        if parts[0] == "line" and parts[2] in ("room", "description"):
            rows.setdefault(int(parts[1]), {})[parts[2]] = f.value
    lines = [f"{n}. {row.get('room', '')}: {row.get('description', '')}" for n, row in sorted(rows.items())]
    return "\n".join(lines) or "(no estimate lines yet)"


def extract_photo(claude: Claude, settings: Settings, claim: ClaimFile, doc: Document, path: Path) -> list[Fact]:
    source = claim.file(doc.file_name)
    content = [image_block(path.read_bytes(), source.media_type),
               text_block("This is a photo of damage to the insured property. Describe it, and give the numbers "
                          f"of the estimate lines it supports.\n\nEstimate lines:\n{estimate_lines_text(claim)}")]
    call = call_for(settings, "extract", f"{claim.claim_number}/extract/{doc.id}", SYSTEM, content, file=doc.file_name)
    result = claude.structured(call, PhotoExtraction)
    facts = [fact(doc, name, value, 1, "", Check.INFERRED) for name, value in (
        ("caption", result.caption), ("location", result.location), ("component", result.component),
        ("damage_type", result.damage_type), ("lines", ",".join(str(n) for n in result.lines)))]
    taken = photos.taken_at(path)
    if taken:
        facts.append(fact(doc, "taken_at", taken.isoformat(), 1, f"EXIF DateTimeOriginal {taken:%Y:%m:%d %H:%M:%S}",
                          Check.VERIFIED, "exif"))
    return facts


def extract_document(claude: Claude, settings: Settings, claim: ClaimFile, doc: Document, path: Path) -> list[Fact]:
    source = claim.file(doc.file_name)
    if doc.kind == DocKind.PHOTO:
        return extract_photo(claude, settings, claim, doc, path)
    if source.media_type == "text/csv":
        return csvdocs.csv_facts(doc, source)
    if doc.kind not in SCHEMAS or source.media_type != "application/pdf":
        return []
    content = [pdf_block(pdf_pages(path, doc.first_page, doc.last_page), title=doc.title),
               text_block(f"{INSTRUCTIONS[doc.kind]} Claim number: {claim.claim_number}.")]
    call = call_for(settings, "extract", f"{claim.claim_number}/extract/{doc.id}", SYSTEM, content,
                    file=doc.file_name, pages=[doc.first_page, doc.last_page], kind=doc.kind.value)
    result = claude.structured(call, SCHEMAS[doc.kind])
    return CONVERTERS[doc.kind](doc, result, doc.first_page - 1)


# Estimates first, so photos can be tied to their line numbers.
ORDER = {DocKind.ESTIMATE: 0, DocKind.POLICY: 1, DocKind.REPORT: 2, DocKind.PAYMENT: 3, DocKind.CORRESPONDENCE: 4,
         DocKind.OTHER: 5, DocKind.PHOTO: 6}


def extract_all(claude: Claude, settings: Settings, claim: ClaimFile, folder: Path) -> None:
    for doc in sorted(claim.documents, key=lambda d: ORDER[d.kind]):
        try:
            claim.facts.extend(extract_document(claude, settings, claim, doc, folder / doc.file_name))
        except ClaudeError as e:
            claim.problems.append(f"{doc.id}: {e}")
