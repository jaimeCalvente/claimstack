"""Keyword search over a claim's pages and the firm's reference folder, with SQLite FTS5.

Pages are cut into passages of a few lines. Scanned pages have no text layer and are not indexed:
what Claude read from them is in the claim file as facts, waiting for a reviewer.
"""

import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from claimstack.models import ClaimFile
from claimstack.pdftext import read_file

REFERENCE = "reference"  # claim value for the firm's reference material
PASSAGE_CHARS = 400
STOPWORDS = {"a", "an", "and", "are", "any", "as", "at", "be", "by", "did", "do", "does", "for", "from", "has", "have",
             "how", "in", "is", "it", "of", "on", "or", "the", "this", "to", "was", "what", "when", "where", "which",
             "who", "why", "will", "with"}


@dataclass(frozen=True)
class Passage:
    claim: str
    document_id: str
    file: str
    page: int
    title: str
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def passages_of(text: str) -> list[list[str]]:
    """Consecutive non-empty lines, grouped until a passage is about PASSAGE_CHARS long."""
    groups, current, size = [], [], 0
    for line in (line.strip() for line in text.splitlines()):
        if not line:
            continue
        current.append(line)
        size += len(line)
        if size >= PASSAGE_CHARS:
            groups.append(current)
            current, size = [], 0
    if current:
        groups.append(current)
    return groups


def fts_query(question: str) -> str:
    words = [w for w in re.findall(r"[a-z0-9&]+", question.lower()) if len(w) > 1 and w not in STOPWORDS]
    return " OR ".join(f'"{w}"' for w in dict.fromkeys(words))


class SearchIndex:
    def __init__(self, path: Path | str = ":memory:"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS passages USING fts5(text, claim UNINDEXED, "
                        "document_id UNINDEXED, file UNINDEXED, page UNINDEXED, title UNINDEXED, "
                        "tokenize='porter unicode61')")

    def _add(self, claim: str, document_id: str, file: str, page: int, title: str, text: str) -> None:
        for lines in passages_of(text):
            self.db.execute("INSERT INTO passages VALUES (?, ?, ?, ?, ?, ?)",
                            ("\n".join(lines), claim, document_id, file, page, title))

    def add_claim(self, claim: ClaimFile) -> None:
        self.db.execute("DELETE FROM passages WHERE claim = ?", (claim.claim_number,))
        for doc in claim.documents:
            source = claim.file(doc.file_name)
            for number in doc.pages:
                page = source.page(number)
                if page and page.has_text_layer:
                    self._add(claim.claim_number, doc.id, doc.file_name, number, doc.title, page.text)
        self.db.commit()

    def add_reference(self, folder: Path) -> None:
        self.db.execute("DELETE FROM passages WHERE claim = ?", (REFERENCE,))
        for path in sorted(folder.glob("*")):
            if path.suffix.lower() not in (".pdf", ".txt", ".md"):
                continue
            source = read_file(path)
            doc_id = f"{REFERENCE}/{path.name}#1-{len(source.pages)}"
            for page in source.pages:
                if page.has_text_layer:
                    self._add(REFERENCE, doc_id, path.name, page.number, path.stem.replace("_", " "), page.text)
        self.db.commit()

    def search(self, claim_number: str, question: str, limit: int = 8, reference: bool = True) -> list[Passage]:
        query = fts_query(question)
        if not query:
            return []
        claims = (claim_number, REFERENCE) if reference else (claim_number, claim_number)
        rows = self.db.execute(
            "SELECT claim, document_id, file, page, title, text FROM passages WHERE passages MATCH ? "
            "AND claim IN (?, ?) ORDER BY bm25(passages), document_id, page, text LIMIT ?",
            (query, *claims, limit)).fetchall()
        return [Passage(claim, doc_id, file, int(page), title, tuple(text.split("\n")))
                for claim, doc_id, file, page, title, text in rows]
