"""The claim file: source files, the logical documents found in them, and facts with their sources."""

from enum import StrEnum

from pydantic import BaseModel, Field


class DocKind(StrEnum):
    ESTIMATE = "estimate"
    POLICY = "policy_declarations"
    REPORT = "report"
    PHOTO = "photo"
    PAYMENT = "payment_record"
    CORRESPONDENCE = "correspondence"
    OTHER = "other"


class Check(StrEnum):
    UNCHECKED = "unchecked"  # just extracted; verify.py replaces this
    VERIFIED = "verified"  # the quote is on the page and the value fits it
    QUOTE_NOT_FOUND = "quote_not_found"
    VALUE_MISMATCH = "value_mismatch"
    VISUAL = "visual"  # scan with no text layer: a reviewer must confirm it
    INFERRED = "inferred"  # Claude's label (a photo's room, a line's component), never used for money
    CONFIRMED = "confirmed"  # a reviewer looked and agreed
    CORRECTED = "corrected"  # a reviewer changed the value
    REJECTED = "rejected"  # a reviewer threw it out; it is kept only for the record


TRUSTED = {Check.VERIFIED, Check.CONFIRMED, Check.CORRECTED}
NEEDS_REVIEW = {Check.QUOTE_NOT_FOUND, Check.VALUE_MISMATCH, Check.VISUAL}


class Page(BaseModel):
    number: int
    text: str = ""
    has_text_layer: bool = False


class SourceFile(BaseModel):
    """One file as it arrived in the claim folder."""

    name: str
    sha256: str
    media_type: str
    pages: list[Page]

    def page(self, number: int) -> Page | None:
        return next((p for p in self.pages if p.number == number), None)


class Document(BaseModel):
    """A logical document: a whole file, or a page range of a combined PDF."""

    id: str  # "<file>#<first>-<last>"
    file_name: str
    kind: DocKind
    title: str
    first_page: int
    last_page: int
    note: str = ""

    @staticmethod
    def make_id(file_name: str, first: int, last: int) -> str:
        return f"{file_name}#{first}-{last}"

    @property
    def pages(self) -> range:
        return range(self.first_page, self.last_page + 1)


class Fact(BaseModel):
    """One value read from a document, with the page and the exact words it came from."""

    id: str  # "<document id>/<field>"
    document_id: str
    field: str  # "summary.rcv", "line.3.quantity", "payment.1.amount", ...
    value: str
    page: int
    quote: str
    check: Check
    method: str = ""  # how the check was done: text_layer, ocr, exif, reviewer
    note: str = ""


class ClaimFile(BaseModel):
    claim_number: str
    files: list[SourceFile] = Field(default_factory=list)
    documents: list[Document] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)  # things a reviewer should know that are not facts

    def file(self, name: str) -> SourceFile:
        return next(f for f in self.files if f.name == name)

    def document(self, doc_id: str) -> Document:
        return next(d for d in self.documents if d.id == doc_id)

    def documents_of(self, kind: DocKind) -> list[Document]:
        return [d for d in self.documents if d.kind == kind]

    def facts_of(self, doc_id: str) -> list[Fact]:
        return [f for f in self.facts if f.document_id == doc_id]

    def needs_review(self) -> list[Fact]:
        return [f for f in self.facts if f.check in NEEDS_REVIEW]
