"""Answers to questions about a claim, with citations checked by code.

Search finds passages; each passage goes to Claude as a custom content document whose blocks are
its lines, with citations turned on. (Citations cannot be combined with structured outputs, so
this step returns text.) Code then checks every citation against the passage that was sent, and
drops any part of the answer that has no valid citation and states a figure.
"""

import re
from typing import Any

from pydantic import BaseModel

from claimstack.calls import call_for, text_block
from claimstack.ports import Claude
from claimstack.search import Passage, SearchIndex
from claimstack.settings import Settings
from claimstack.text import normalise

SYSTEM = """\
You answer an adjuster's questions about one property insurance claim, using only the documents provided. \
Each document is one passage from a page of the claim file or of the firm's reference material.

Cite the documents for every statement of fact. Keep the answer short and plain. If the documents do not \
answer the question, say so in one sentence."""

NOT_FOUND = "The claim file does not answer this question."
_DIGIT = re.compile(r"\d")


def _squash(text: str) -> str:
    """The API joins cited blocks with no separator, so compare without any whitespace."""
    return "".join(normalise(text).split())


class AnswerSource(BaseModel):
    document_id: str
    file: str
    page: int
    quote: str


class AnswerPart(BaseModel):
    text: str
    sources: list[AnswerSource] = []


class Answer(BaseModel):
    question: str
    parts: list[AnswerPart]
    found: bool
    dropped: list[str] = []  # parts removed because nothing in the file supports them

    @property
    def text(self) -> str:
        return "".join(p.text for p in self.parts).strip()


def question_key(claim_number: str, question: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", question.lower()).strip("-")[:60].rstrip("-")
    return f"{claim_number}/answer/{slug}"


def passage_document(passage: Passage) -> dict[str, Any]:
    return {
        "type": "document",
        "source": {"type": "content", "content": [{"type": "text", "text": line} for line in passage.lines]},
        "title": f"{passage.file}, page {passage.page}",
        "context": f"Document: {passage.title}",
        "citations": {"enabled": True},
    }


def answer(claude: Claude, settings: Settings, index: SearchIndex, claim_number: str, question: str) -> Answer:
    passages = index.search(claim_number, question)
    if not passages:
        return Answer(question=question, parts=[AnswerPart(text=NOT_FOUND)], found=False)
    content = [passage_document(p) for p in passages] + [text_block(question)]
    call = call_for(settings, "answer", question_key(claim_number, question), SYSTEM, content, question=question,
                    passages=[f"{p.document_id} p{p.page}" for p in passages])
    kept, dropped = [], []
    for part in claude.cited(call):
        sources = []
        for c in part.citations:
            if 0 <= c.document_index < len(passages):
                passage = passages[c.document_index]
                cited = "".join(passage.lines[c.start_block_index:c.end_block_index])
                if _squash(c.cited_text) and _squash(c.cited_text) in _squash(cited):
                    sources.append(AnswerSource(document_id=passage.document_id, file=passage.file,
                                                page=passage.page, quote=c.cited_text))
        if part.citations and not sources:
            dropped.append(part.text)  # it cited something, but not anything we sent
        elif not part.citations and _DIGIT.search(part.text):
            dropped.append(part.text)  # a figure with no source
        else:
            kept.append(AnswerPart(text=part.text, sources=sources))
    found = any(p.sources for p in kept)
    if not found:
        kept = [AnswerPart(text=NOT_FOUND)]
    return Answer(question=question, parts=kept, found=found, dropped=dropped)
