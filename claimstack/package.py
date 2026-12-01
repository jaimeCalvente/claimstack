"""The carrier-ready PDF package: cover letter, damage summary, reconciliation table, photo log,
missing documents and a document index with page references. It is only built once a named
reviewer has approved every section."""

from datetime import datetime
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image as PilImage
from pydantic import BaseModel
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from claimstack.draft import SECTION_TITLES, Section
from claimstack.models import ClaimFile, DocKind
from claimstack.money import fmt
from claimstack.placeholders import DOCUMENT_INDEX, RECONCILIATION, Ref
from claimstack.reconcile import LABELS, Reconciliation, Source


class Approval(BaseModel):
    reviewer: str
    at: datetime


class PackageNotReady(Exception):
    pass


STYLES = getSampleStyleSheet()
BODY = ParagraphStyle("body", parent=STYLES["BodyText"], fontSize=10, leading=14)
SMALL = ParagraphStyle("small", parent=BODY, fontSize=8, leading=10, textColor=colors.HexColor("#5f5b55"))
H1 = ParagraphStyle("h1", parent=STYLES["Heading1"], fontSize=16, textColor=colors.HexColor("#0f6b6e"))
H2 = ParagraphStyle("h2", parent=STYLES["Heading2"], fontSize=12.5, textColor=colors.HexColor("#0f6b6e"))
GRID = TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("LINEBELOW", (0, 0), (-1, 0), 0.6, colors.grey),
                   ("VALIGN", (0, 0), (-1, -1), "TOP"), ("ALIGN", (1, 1), (1, -1), "RIGHT")])


def ref_label(ref: Ref | Source, claim: ClaimFile) -> str:
    if ref.document_id == RECONCILIATION:
        return "reconciliation table"
    if ref.document_id == DOCUMENT_INDEX:
        return "document index"
    doc = next((d for d in claim.documents if d.id == ref.document_id), None)
    name = doc.file_name if doc else ref.document_id
    return f"{name} p.{ref.page}"


def _sentences(section: Section, claim: ClaimFile) -> list:
    flow = []
    for paragraph in section.paragraphs:
        parts = []
        for sentence in paragraph:
            text = escape(sentence.text)
            refs = "; ".join(dict.fromkeys(ref_label(r, claim) for r in sentence.sources))
            if refs:
                text += f' <font size="7" color="#5f5b55">[{escape(refs)}]</font>'
            parts.append(text)
        flow.append(Paragraph(" ".join(parts), BODY))
        flow.append(Spacer(1, 6))
    return flow


def _money_rows(result: Reconciliation, claim: ClaimFile) -> list[list[str]]:
    def src(name: str) -> str:
        labels = dict.fromkeys(ref_label(s, claim) for s in result.sources.get(name, []))
        return "; ".join(labels) or "worked out by code"

    rows = [["", "Amount", "Source"],
            ["Replacement cost value (RCV)", fmt(result.rcv), src("rcv")],
            ["Less recoverable depreciation", f"({fmt(result.recoverable)})", src("recoverable")],
            ["Less non-recoverable depreciation", f"({fmt(result.non_recoverable)})", src("non_recoverable")],
            ["Actual cash value (ACV)", fmt(result.acv), src("acv")],
            [f"Less deductible: {result.deductible_basis}", f"({fmt(result.deductible)})", src("deductible")],
            ["Amount due on ACV", fmt(result.amount_due), "worked out by code"],
            ["Less payments received", f"({fmt(result.paid)})", src("paid")],
            ["Amount still owed now", fmt(result.still_owed), "worked out by code"],
            ["Recoverable depreciation, payable once repairs are complete", fmt(result.recoverable),
             src("recoverable")]]
    return [[Paragraph(escape(a), SMALL if i == 0 else BODY), b, Paragraph(escape(c), SMALL)]
            for i, (a, b, c) in enumerate(rows)]


def _reconciliation(result: Reconciliation, claim: ClaimFile) -> list:
    table = Table(_money_rows(result, claim), colWidths=[3.1 * inch, 1.1 * inch, 2.6 * inch])
    table.setStyle(GRID)
    checked = [c for c in result.checks if c.ok]
    note = (f"The {result.line_count} estimate lines add up to the totals on the estimate's summary page "
            f"(page {checked[0].source.page}): {', '.join(LABELS[c.name] for c in checked)}.")
    flow = [Paragraph("Reconciliation", H2), table, Spacer(1, 8), Paragraph(escape(note), SMALL)]
    if result.supplements:
        flow.append(Spacer(1, 8))
        flow.append(Paragraph("Items for a supplement request", H2))
        for s in result.supplements:
            amount = f" Estimated at {fmt(s.estimate)}." if s.estimate is not None else ""
            flow.append(Paragraph(escape(f"{s.title}. {s.reason}{amount}"), BODY))
    return flow


def _thumbnail(path: Path, width: float) -> Image:
    with PilImage.open(path) as image:
        image = image.convert("RGB")
        image.thumbnail((900, 900))
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=80)
        ratio = image.height / image.width
    buffer.seek(0)
    return Image(buffer, width=width, height=width * ratio)


def _photo_log(section: Section, claim: ClaimFile, folder: Path) -> list:
    flow = [Paragraph(SECTION_TITLES["photo_log"], H2)]
    photos = {d.id: d.file_name for d in claim.documents_of(DocKind.PHOTO)}
    for paragraph in section.paragraphs:
        photo_files = [photos[r.document_id] for s in paragraph for r in s.sources if r.document_id in photos]
        text = _sentences(Section(kind="photo_log", title="", paragraphs=[paragraph]), claim)
        if photo_files:
            image = _thumbnail(folder / photo_files[0], 2.2 * inch)
            row = Table([[image, text]], colWidths=[2.4 * inch, 4.4 * inch])
            row.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
            flow.append(KeepTogether([row, Spacer(1, 10)]))
        else:
            flow += text
    return flow


def _document_index(claim: ClaimFile) -> list:
    rows = [["Document", "Kind", "File", "Pages"]]
    for d in claim.documents:
        rows.append([Paragraph(escape(d.title), BODY), d.kind.value.replace("_", " "), Paragraph(escape(d.file_name),
                     SMALL), f"{d.first_page}-{d.last_page}"])
    table = Table(rows, colWidths=[3.0 * inch, 1.2 * inch, 2.0 * inch, 0.6 * inch])
    table.setStyle(GRID)
    return [Paragraph("Document index", H2), table]


def build_package(claim: ClaimFile, result: Reconciliation, sections: list[Section],
                  approvals: dict[str, Approval], folder: Path) -> bytes:
    by_kind = {s.kind: s for s in sections}
    not_ready = [title for kind, title in SECTION_TITLES.items()
                 if kind not in by_kind or not by_kind[kind].passed or kind not in approvals]
    if not_ready:
        raise PackageNotReady("Every section must pass its checks and be approved first: " + ", ".join(not_ready))
    if result.blocks:
        raise PackageNotReady("The package is blocked: " + "; ".join(result.blocks))

    flow = [Paragraph(escape(f"Claim package, claim {claim.claim_number}"), H1)]
    flow += _sentences(by_kind["cover_letter"], claim)
    flow += [PageBreak(), Paragraph(SECTION_TITLES["damage_summary"], H2)]
    flow += _sentences(by_kind["damage_summary"], claim)
    flow += [Spacer(1, 10)] + _reconciliation(result, claim)
    if claim.documents_of(DocKind.PHOTO):
        flow += [PageBreak()] + _photo_log(by_kind["photo_log"], claim, folder)
    flow += [PageBreak(), Paragraph(SECTION_TITLES["missing_documents"], H2)]
    flow += _sentences(by_kind["missing_documents"], claim)
    flow += [Spacer(1, 10)] + _document_index(claim)
    flow += [Spacer(1, 14), Paragraph("Approvals", H2)]
    for kind, title in SECTION_TITLES.items():
        approval = approvals[kind]
        flow.append(Paragraph(escape(f"{title}: approved by {approval.reviewer} on {approval.at:%B %d, %Y}"),
                              SMALL))

    buffer = BytesIO()

    def footer(canvas, doc) -> None:
        canvas.setFont("Helvetica", 8)
        canvas.drawString(0.75 * inch, 0.5 * inch, f"Claim {claim.claim_number}")
        canvas.drawRightString(letter[0] - 0.75 * inch, 0.5 * inch, f"Page {doc.page}")

    document = SimpleDocTemplate(buffer, pagesize=letter, title=f"Claim package {claim.claim_number}",
                                 leftMargin=0.75 * inch, rightMargin=0.75 * inch, topMargin=0.75 * inch,
                                 bottomMargin=0.8 * inch, invariant=1)
    document.build(flow, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
