"""Drafting: Claude writes the package sections with placeholders instead of figures, and code
fills the figures in and runs the guard. A section that fails the guard is rejected and never
shown to a reviewer as a draft."""

from typing import Literal

from pydantic import BaseModel, Field

from claimstack import ledger, placeholders
from claimstack.calls import call_for, text_block
from claimstack.guard import check_sentence, claim_numbers, fill
from claimstack.models import ClaimFile, DocKind
from claimstack.placeholders import Placeholder, Ref
from claimstack.ports import Claude
from claimstack.reconcile import Reconciliation
from claimstack.settings import Settings

REQUIRED_KINDS = [DocKind.ESTIMATE, DocKind.POLICY, DocKind.REPORT, DocKind.PHOTO, DocKind.PAYMENT]
SectionKind = Literal["cover_letter", "damage_summary", "photo_log", "missing_documents"]
# In the order a reviewer works through them. The reconciliation table is written by code, not Claude.
SECTION_TITLES = {"damage_summary": "Damage summary by room", "reconciliation": "Reconciliation table",
                  "cover_letter": "Cover letter", "photo_log": "Photo log", "missing_documents": "Missing documents"}
RECONCILIATION_ROWS = [
    ("rcv_total", "Replacement cost value"), ("recoverable_depreciation", "Less recoverable depreciation"),
    ("non_recoverable_depreciation", "Less non-recoverable depreciation"), ("acv_total", "Actual cash value"),
    ("deductible", "Less the deductible"), ("amount_due", "Amount due on the actual cash value"),
    ("paid_to_date", "Less payments received"), ("amount_outstanding", "Amount still owed now"),
]

SYSTEM = """\
You draft the sections of a claim package that a public adjusting firm sends to an insurance carrier. \
A reviewer at the firm checks and approves every section before anything is sent.

Write in plain, polite, factual English. Do not argue coverage or make promises.

Never type a figure, a date, a name or an address yourself. Use the placeholders listed, written exactly like \
{{amount_outstanding}}; code replaces them with values from the claim file. If no placeholder exists for a \
figure, leave the figure out.

Every sentence that states a fact must cite the document id and page it comes from. A sentence that uses a \
placeholder must cite one of that placeholder's sources. Figures worked out by code cite the document id \
"reconciliation"; statements about which documents are in the file cite "document_index". Only sentences \
with no facts at all, such as a greeting or a closing line, may be marked factual: false.

Write these sections:
- cover_letter: a short letter to the carrier presenting the package and the amount still owed.
- damage_summary: the damage by room or area, with each area's replacement cost.
- photo_log: one sentence per photo saying what it shows and which estimate lines it supports.
- missing_documents: one sentence per missing document, or one sentence saying none are missing."""


class DraftRef(BaseModel):
    document_id: str
    page: int = Field(description="Page number in that document's file; 0 for reconciliation or document_index")


class DraftSentence(BaseModel):
    text: str = Field(description="The sentence, with {{placeholders}} for every figure, date, name and address")
    factual: bool
    sources: list[DraftRef]


class DraftParagraph(BaseModel):
    sentences: list[DraftSentence]


class DraftSection(BaseModel):
    kind: SectionKind
    paragraphs: list[DraftParagraph]


class Draft(BaseModel):
    sections: list[DraftSection]


class Sentence(BaseModel):
    text: str  # with the figures filled in
    template: str  # as Claude wrote it
    factual: bool
    sources: list[Ref]


class Section(BaseModel):
    kind: str
    title: str
    paragraphs: list[list[Sentence]]
    problems: list[str] = []

    @property
    def passed(self) -> bool:
        return not self.problems

    @property
    def text(self) -> str:
        return "\n\n".join(" ".join(s.text for s in paragraph) for paragraph in self.paragraphs)


class DraftBlocked(Exception):
    pass


def missing_kinds(claim: ClaimFile) -> list[DocKind]:
    present = {d.kind for d in claim.documents}
    return [kind for kind in REQUIRED_KINDS if kind not in present]


def context(claim: ClaimFile, result: Reconciliation, values: dict[str, Placeholder]) -> str:
    """What Claude needs to know, written out as plain text."""
    out = ["Documents in the claim file (document id, kind, title, pages):"]
    out += [f"- {d.id} | {d.kind.value} | {d.title} | pages {d.first_page}-{d.last_page}" for d in claim.documents]
    missing = missing_kinds(claim)
    out.append("Missing documents: " + (", ".join(k.value for k in missing) if missing else "none"))
    out.append("\nPlaceholders (name | meaning | sources as document id:page):")
    for p in values.values():
        refs = ", ".join(f"{r.document_id}:{r.page}" for r in p.sources)
        out.append(f"- {{{{{p.name}}}}} | {p.meaning} | {refs}")
    estimate = ledger.estimate_ids(claim)
    if estimate:
        out.append("\nEstimate lines (number, room, description, page):")
        out += [f"- {line.number} | {line.text('room')} | {line.text('description')} | page {line.page}"
                for line in ledger.line_items(claim, estimate[0])]
    out.append("\nPhotos (document id, caption, estimate lines):")
    for doc_id, fields in ledger.photos(claim):
        caption = fields["caption"].value if "caption" in fields else ""
        lines = fields["lines"].value if "lines" in fields else ""
        out.append(f"- {doc_id} | {caption} | lines {lines or 'none'}")
    findings = ledger.findings(claim)
    if findings:
        out.append("\nReport findings (document id, page, text):")
        out += [f"- {r.document_id} | page {r.fields['text'].fact.page} | {r.text('text')}" for r in findings]
    if result.supplements:
        out.append("\nPossible supplement items found by code:")
        out += [f"- {s.title}: {s.reason}" for s in result.supplements]
    if result.warnings:
        out.append("\nPoints the reviewer should know:")
        out += [f"- {w}" for w in result.warnings]
    return "\n".join(out)


def guard_section(section: DraftSection, claim: ClaimFile, values: dict[str, Placeholder]) -> Section:
    known = claim_numbers(claim, values)
    paragraphs, problems = [], []
    for paragraph in section.paragraphs:
        sentences = []
        for s in paragraph.sentences:
            refs = [Ref(document_id=r.document_id, page=r.page) for r in s.sources]
            for problem in check_sentence(s.text, s.factual, refs, claim, values, known):
                problems.append(f"{problem}: \"{s.text}\"")
            sentences.append(Sentence(text=fill(s.text, values), template=s.text, factual=s.factual, sources=refs))
        paragraphs.append(sentences)
    return Section(kind=section.kind, title=SECTION_TITLES[section.kind], paragraphs=paragraphs, problems=problems)


def reconciliation_section(claim: ClaimFile, values: dict[str, Placeholder]) -> Section:
    """The figures as sentences written by code, each citing where its value comes from."""
    known = claim_numbers(claim, values)
    sentences, problems = [], []
    for name, label in RECONCILIATION_ROWS:
        if name not in values:
            continue
        template = f"{label}: {{{{{name}}}}}."
        refs = values[name].sources
        problems += check_sentence(template, True, refs, claim, values, known)
        sentences.append(Sentence(text=fill(template, values), template=template, factual=True, sources=refs))
    return Section(kind="reconciliation", title=SECTION_TITLES["reconciliation"],
                   paragraphs=[[s] for s in sentences], problems=problems)


def draft_package(claude: Claude, settings: Settings, claim: ClaimFile, result: Reconciliation) -> list[Section]:
    if result.blocks:
        raise DraftBlocked("The package is blocked: " + "; ".join(result.blocks))
    if claim.needs_review() or result.pending:
        raise DraftBlocked("Some facts still wait for a reviewer")
    values = placeholders.build(claim, result)
    call = call_for(settings, "draft", f"{claim.claim_number}/draft/package", SYSTEM,
                    [text_block(context(claim, result, values)),
                     text_block(f"Draft the package sections for claim {claim.claim_number}.")],
                    claim=claim.claim_number)
    draft = claude.structured(call, Draft)
    drafted = {s.kind: guard_section(s, claim, values) for s in draft.sections}
    drafted["reconciliation"] = reconciliation_section(claim, values)
    return [drafted.get(kind) or Section(kind=kind, title=title, paragraphs=[],
                                         problems=["Claude did not draft this section"])
            for kind, title in SECTION_TITLES.items()]


def edit_section(section: Section, texts: list[list[str]], claim: ClaimFile, result: Reconciliation) -> Section:
    """A reviewer's rewording. Each sentence keeps its sources, and the guard runs again on the new words,
    so a figure typed by hand must still be one from the claim file."""
    if section.kind == "reconciliation":
        raise ValueError("The reconciliation table is written by code and cannot be edited")
    if [len(p) for p in texts] != [len(p) for p in section.paragraphs]:
        raise ValueError("Keep the same paragraphs and sentences; only their words can change")
    values = placeholders.build(claim, result)
    known = claim_numbers(claim, values)
    paragraphs, problems = [], []
    for old_paragraph, new_paragraph in zip(section.paragraphs, texts, strict=True):
        sentences = []
        for old, text in zip(old_paragraph, new_paragraph, strict=True):
            text = " ".join(text.split())
            for problem in check_sentence(text, old.factual, old.sources, claim, values, known):
                problems.append(f"{problem}: \"{text}\"")
            sentences.append(Sentence(text=fill(text, values), template=text, factual=old.factual,
                                      sources=old.sources))
        paragraphs.append(sentences)
    return Section(kind=section.kind, title=section.title, paragraphs=paragraphs, problems=problems)
