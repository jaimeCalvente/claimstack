"""Intake: read every file of a claim and find the logical documents in it.

PDFs go to Claude for classification and splitting. Photos, CSV files and unsupported formats
are sorted by code, because their type is clear from the file itself.
"""

import csv
import io
from pathlib import Path

from claimstack.classify import classify_pdf
from claimstack.models import ClaimFile, DocKind, Document, SourceFile
from claimstack.pdftext import read_file
from claimstack.ports import Claude, ClaudeError
from claimstack.settings import Settings

PAYMENT_COLUMNS = {"date", "amount"}
ESTIMATE_COLUMNS = {"description", "quantity", "rcv"}


def csv_kind(text: str) -> DocKind:
    header = {name.strip().lower() for name in next(csv.reader(io.StringIO(text)), [])}
    if ESTIMATE_COLUMNS <= header:
        return DocKind.ESTIMATE
    if PAYMENT_COLUMNS <= header:
        return DocKind.PAYMENT
    return DocKind.OTHER


def _whole(source: SourceFile, kind: DocKind, title: str, note: str = "") -> Document:
    last = len(source.pages)
    return Document(id=Document.make_id(source.name, 1, last), file_name=source.name, kind=kind, title=title,
                    first_page=1, last_page=last, note=note)


def sort_file(claude: Claude, settings: Settings, claim_number: str, path: Path,
              source: SourceFile) -> tuple[list[Document], str | None]:
    if source.media_type == "application/pdf":
        try:
            return classify_pdf(claude, settings, claim_number, source, path)
        except ClaudeError as e:
            return [_whole(source, DocKind.OTHER, source.name, note=str(e))], f"{source.name}: {e}"
    if source.media_type.startswith("image/"):
        return [_whole(source, DocKind.PHOTO, f"Photo {source.name}")], None
    if source.media_type == "text/csv":
        kind = csv_kind(source.pages[0].text)
        titles = {DocKind.PAYMENT: "Payment ledger", DocKind.ESTIMATE: "Estimate line items (CSV export)"}
        if kind == DocKind.OTHER:
            return [_whole(source, kind, source.name)], f"{source.name}: CSV columns not recognised"
        return [_whole(source, kind, titles[kind])], None
    if path.suffix.lower() == ".esx":
        note = "Xactimate .esx files are not read. Export the estimate as a PDF report or a CSV of line items."
        return [_whole(source, DocKind.OTHER, source.name, note=note)], f"{source.name}: {note}"
    return [_whole(source, DocKind.OTHER, source.name, note="File type not read")], f"{source.name}: not read"


def read_claim(claude: Claude, settings: Settings, claim_number: str, paths: list[Path]) -> ClaimFile:
    claim = ClaimFile(claim_number=claim_number)
    for path in paths:
        source = read_file(path)
        claim.files.append(source)
        documents, problem = sort_file(claude, settings, claim_number, path, source)
        claim.documents.extend(documents)
        if problem:
            claim.problems.append(problem)
    return claim
