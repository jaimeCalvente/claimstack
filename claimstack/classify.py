"""Classify a PDF and split it into logical documents. Claude proposes page ranges; code checks
that they cover the file exactly before anything is trusted."""

from pathlib import Path

from pydantic import BaseModel, Field

from claimstack.calls import call_for, pdf_block, text_block
from claimstack.models import DocKind, Document, SourceFile
from claimstack.ports import Claude
from claimstack.settings import Settings

SYSTEM = """\
You sort the documents of a US property insurance claim. You are given one PDF file. It may hold a single \
document, or several documents that were scanned or merged into one file.

Split the file into its logical documents and give each one a kind:
- estimate: a repair estimate with priced line items, such as an Xactimate report
- policy_declarations: the declarations pages of the insurance policy
- report: an engineer's, adjuster's or inspector's report, including handwritten field notes
- payment_record: a check, a payment letter or a payment ledger
- correspondence: letters or emails about the claim that are not reports
- other: anything else

Page numbers are 1-based and refer to this file. Together the documents must cover every page once, in order. \
Give each document a short plain title, such as "Engineer's report, R. Patel, September 18, 2026"."""


class Part(BaseModel):
    kind: DocKind
    title: str
    first_page: int
    last_page: int


class Classification(BaseModel):
    documents: list[Part] = Field(description="The logical documents in page order")


def ranges_problem(parts: list[Part], page_count: int) -> str | None:
    """Why the page ranges are unusable, or None when they cover 1..page_count exactly once."""
    expected = 1
    for part in parts:
        if part.first_page != expected or part.last_page < part.first_page:
            return f"pages {part.first_page}-{part.last_page} do not follow on from page {expected - 1}"
        expected = part.last_page + 1
    if expected != page_count + 1:
        return f"the documents cover {expected - 1} of {page_count} pages"
    return None


def classify_pdf(claude: Claude, settings: Settings, claim_number: str, source: SourceFile,
                 path: Path) -> tuple[list[Document], str | None]:
    """The documents in one PDF, and a problem for the reviewer when Claude's split could not be used."""
    call = call_for(
        settings, "classify", f"{claim_number}/classify/{source.name}", SYSTEM,
        [pdf_block(path.read_bytes(), title=source.name),
         text_block(f"File name: {source.name}. It has {len(source.pages)} pages.")],
        file=source.name, pages=len(source.pages),
    )
    result = claude.structured(call, Classification)
    problem = ranges_problem(result.documents, len(source.pages))
    if problem:
        whole = Document(id=Document.make_id(source.name, 1, len(source.pages)), file_name=source.name,
                         kind=DocKind.OTHER, title=source.name, first_page=1, last_page=len(source.pages),
                         note=f"Could not split this file: {problem}")
        return [whole], f"{source.name}: could not split the file ({problem}); a reviewer must sort it"
    documents = [
        Document(id=Document.make_id(source.name, p.first_page, p.last_page), file_name=source.name, kind=p.kind,
                 title=p.title, first_page=p.first_page, last_page=p.last_page)
        for p in result.documents
    ]
    return documents, None
