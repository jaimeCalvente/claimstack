"""The claim file in SQLite: claims, files, documents, facts, line items, payments, package
sections, approvals and an audit log of every change.

Line items and payments are derived from facts and rewritten on every save, so other readers
(the MCP server in a later phase) can query them without knowing about facts.
"""

import json
import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from claimstack import ledger
from claimstack.draft import SECTION_TITLES, Section
from claimstack.models import ClaimFile, Document, Fact, SourceFile
from claimstack.package import Approval
from claimstack.reconcile import Reconciliation

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    claim_number TEXT PRIMARY KEY, insured TEXT, property_address TEXT, date_of_loss TEXT, status TEXT NOT NULL,
    folder TEXT NOT NULL, reconciliation TEXT, problems TEXT NOT NULL DEFAULT '[]', updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS files (
    claim_number TEXT NOT NULL, name TEXT NOT NULL, sha256 TEXT NOT NULL, media_type TEXT NOT NULL,
    pages TEXT NOT NULL, PRIMARY KEY (claim_number, name));
CREATE TABLE IF NOT EXISTS documents (
    claim_number TEXT NOT NULL, id TEXT NOT NULL, file_name TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
    first_page INTEGER NOT NULL, last_page INTEGER NOT NULL, note TEXT NOT NULL, position INTEGER NOT NULL,
    PRIMARY KEY (claim_number, id));
CREATE TABLE IF NOT EXISTS facts (
    claim_number TEXT NOT NULL, id TEXT NOT NULL, document_id TEXT NOT NULL, field TEXT NOT NULL, value TEXT NOT NULL,
    page INTEGER NOT NULL, quote TEXT NOT NULL, "check" TEXT NOT NULL, method TEXT NOT NULL, note TEXT NOT NULL,
    position INTEGER NOT NULL, PRIMARY KEY (claim_number, id));
CREATE TABLE IF NOT EXISTS line_items (
    claim_number TEXT NOT NULL, document_id TEXT NOT NULL, line INTEGER NOT NULL, room TEXT, description TEXT,
    quantity TEXT, unit TEXT, rcv TEXT, depreciation TEXT, depreciation_type TEXT, acv TEXT, page INTEGER);
CREATE TABLE IF NOT EXISTS payments (
    claim_number TEXT NOT NULL, document_id TEXT NOT NULL, number INTEGER NOT NULL, paid_on TEXT, payer TEXT,
    amount TEXT, reference TEXT, check_number TEXT, page INTEGER);
CREATE TABLE IF NOT EXISTS sections (
    claim_number TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL, state TEXT NOT NULL, body TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL, PRIMARY KEY (claim_number, kind));
CREATE TABLE IF NOT EXISTS approvals (
    claim_number TEXT NOT NULL, kind TEXT NOT NULL, reviewer TEXT NOT NULL, approved_at TEXT NOT NULL,
    PRIMARY KEY (claim_number, kind));
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, claim_number TEXT NOT NULL, actor TEXT NOT NULL, action TEXT NOT NULL,
    detail TEXT NOT NULL, at TEXT NOT NULL);
"""


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Store:
    def __init__(self, path: Path | str, read_only: bool = False):
        if read_only:
            # SQLite itself refuses every write on this connection.
            self.db = sqlite3.connect(f"{Path(path).resolve().as_uri()}?mode=ro", uri=True, check_same_thread=False)
        else:
            if isinstance(path, Path):
                path.parent.mkdir(parents=True, exist_ok=True)
            self.db = sqlite3.connect(str(path), check_same_thread=False)
            self.db.executescript(SCHEMA)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()

    def _rows(self, sql: str, *args: Any) -> list[dict[str, Any]]:
        with self.lock:
            return [dict(r) for r in self.db.execute(sql, args).fetchall()]

    # Claims -----------------------------------------------------------------------------------------

    def save_claim(self, claim: ClaimFile, folder: Path, result: Reconciliation, status: str, actor: str,
                   action: str) -> None:
        header = ledger.header(claim)
        n = claim.claim_number
        with self.lock, self.db:
            self.db.execute(
                "INSERT INTO claims VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(claim_number) DO UPDATE SET "
                "insured=excluded.insured, property_address=excluded.property_address, "
                "date_of_loss=excluded.date_of_loss, status=excluded.status, folder=excluded.folder, "
                "reconciliation=excluded.reconciliation, problems=excluded.problems, updated_at=excluded.updated_at",
                (n, header["insured"], header["property_address"], header["date_of_loss"], status, str(folder),
                 result.model_dump_json(), json.dumps(claim.problems), now()))
            for table in ("files", "documents", "facts", "line_items", "payments"):
                self.db.execute(f"DELETE FROM {table} WHERE claim_number = ?", (n,))
            self.db.executemany("INSERT INTO files VALUES (?, ?, ?, ?, ?)", [
                (n, f.name, f.sha256, f.media_type, json.dumps([p.model_dump() for p in f.pages]))
                for f in claim.files])
            self.db.executemany("INSERT INTO documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                (n, d.id, d.file_name, d.kind.value, d.title, d.first_page, d.last_page, d.note, i)
                for i, d in enumerate(claim.documents)])
            self._write_facts(n, claim.facts)
            self._write_derived(claim)
            self._audit(n, actor, action, f"{len(claim.documents)} documents, {len(claim.facts)} facts, "
                                          f"status {status}")

    def _write_facts(self, n: str, facts: list[Fact]) -> None:
        self.db.execute("DELETE FROM facts WHERE claim_number = ?", (n,))
        self.db.executemany('INSERT INTO facts VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)', [
            (n, f.id, f.document_id, f.field, f.value, f.page, f.quote, f.check.value, f.method, f.note, i)
            for i, f in enumerate(facts)])

    def _write_derived(self, claim: ClaimFile) -> None:
        n = claim.claim_number
        self.db.execute("DELETE FROM line_items WHERE claim_number = ?", (n,))
        self.db.execute("DELETE FROM payments WHERE claim_number = ?", (n,))
        for doc_id in ledger.estimate_ids(claim):
            self.db.executemany("INSERT INTO line_items VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
                (n, doc_id, r.number, r.text("room"), r.text("description"), r.text("quantity"), r.text("unit"),
                 r.text("rcv"), r.text("depreciation"), r.text("depreciation_type"), r.text("acv"), r.page)
                for r in ledger.line_items(claim, doc_id)])
        self.db.executemany("INSERT INTO payments VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (n, r.document_id, r.number, r.text("paid_on"), r.text("payer"), r.text("amount"), r.text("reference"),
             r.text("check_number"), r.page) for r in ledger.payments(claim)])

    def update_facts(self, claim: ClaimFile, result: Reconciliation, status: str, actor: str, action: str,
                     detail: str) -> None:
        with self.lock, self.db:
            self._write_facts(claim.claim_number, claim.facts)
            self._write_derived(claim)
            self.db.execute("UPDATE claims SET reconciliation = ?, status = ?, updated_at = ? WHERE claim_number = ?",
                            (result.model_dump_json(), status, now(), claim.claim_number))
            self._audit(claim.claim_number, actor, action, detail)

    def load_claim(self, claim_number: str) -> ClaimFile | None:
        if not self.claim(claim_number):
            return None
        files = [SourceFile(name=r["name"], sha256=r["sha256"], media_type=r["media_type"],
                            pages=json.loads(r["pages"]))
                 for r in self._rows("SELECT * FROM files WHERE claim_number = ? ORDER BY rowid", claim_number)]
        documents = [Document(**{k: r[k] for k in ("id", "file_name", "kind", "title", "first_page", "last_page",
                                                   "note")})
                     for r in self._rows("SELECT * FROM documents WHERE claim_number = ? ORDER BY position",
                                         claim_number)]
        facts = [Fact(**{k: r[k] for k in ("id", "document_id", "field", "value", "page", "quote", "check", "method",
                                           "note")})
                 for r in self._rows("SELECT * FROM facts WHERE claim_number = ? ORDER BY position", claim_number)]
        problems = json.loads(self.claim(claim_number)["problems"])
        return ClaimFile(claim_number=claim_number, files=files, documents=documents, facts=facts, problems=problems)

    def claim(self, claim_number: str) -> dict[str, Any] | None:
        rows = self._rows("SELECT * FROM claims WHERE claim_number = ?", claim_number)
        return rows[0] if rows else None

    def claims(self) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM claims ORDER BY claim_number")

    def reconciliation(self, claim_number: str) -> Reconciliation:
        return Reconciliation.model_validate_json(self.claim(claim_number)["reconciliation"])

    def set_status(self, claim_number: str, status: str) -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE claims SET status = ?, updated_at = ? WHERE claim_number = ?",
                            (status, now(), claim_number))

    def line_items(self, claim_number: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM line_items WHERE claim_number = ? ORDER BY line", claim_number)

    def payments(self, claim_number: str) -> list[dict[str, Any]]:
        return self._rows("SELECT * FROM payments WHERE claim_number = ? ORDER BY document_id, number", claim_number)

    # Package sections and approvals -----------------------------------------------------------------

    def save_sections(self, claim_number: str, sections: list[Section], actor: str) -> None:
        with self.lock, self.db:
            self.db.execute("DELETE FROM sections WHERE claim_number = ?", (claim_number,))
            self.db.execute("DELETE FROM approvals WHERE claim_number = ?", (claim_number,))
            self.db.executemany("INSERT INTO sections VALUES (?, ?, ?, ?, ?, '', ?)", [
                (claim_number, s.kind, s.title, "in_review" if s.passed else "rejected", s.model_dump_json(), now())
                for s in sections])
            rejected = [s.title for s in sections if not s.passed]
            detail = f"{len(sections)} sections drafted" + (f"; rejected by the guard: {', '.join(rejected)}"
                                                            if rejected else "")
            self._audit(claim_number, actor, "draft", detail)

    def replace_section(self, claim_number: str, section: Section, actor: str) -> None:
        state = "in_review" if section.passed else "rejected"
        with self.lock, self.db:
            self.db.execute("UPDATE sections SET body = ?, state = ?, note = '', updated_at = ? WHERE claim_number = ? "
                            "AND kind = ?", (section.model_dump_json(), state, now(), claim_number, section.kind))
            self.db.execute("DELETE FROM approvals WHERE claim_number = ? AND kind = ?", (claim_number, section.kind))
            detail = section.kind + ("" if section.passed else f"; rejected by the guard: {section.problems[0]}")
            self._audit(claim_number, actor, "edit_section", detail)

    def clear_sections(self, claim_number: str, actor: str, reason: str) -> None:
        with self.lock, self.db:
            removed = self.db.execute("DELETE FROM sections WHERE claim_number = ?", (claim_number,)).rowcount
            self.db.execute("DELETE FROM approvals WHERE claim_number = ?", (claim_number,))
            if removed:
                self._audit(claim_number, actor, "discard_drafts", reason)

    def sections(self, claim_number: str) -> list[dict[str, Any]]:
        rows = self._rows("SELECT s.*, a.reviewer, a.approved_at FROM sections s LEFT JOIN approvals a "
                          "ON a.claim_number = s.claim_number AND a.kind = s.kind WHERE s.claim_number = ?",
                          claim_number)
        order = list(SECTION_TITLES)
        return sorted(rows, key=lambda r: order.index(r["kind"]) if r["kind"] in order else len(order))

    def section_models(self, claim_number: str) -> list[Section]:
        return [Section.model_validate_json(r["body"]) for r in self.sections(claim_number)]

    def set_section_state(self, claim_number: str, kind: str, state: str, actor: str, action: str,
                          note: str = "") -> None:
        with self.lock, self.db:
            self.db.execute("UPDATE sections SET state = ?, note = ?, updated_at = ? WHERE claim_number = ? AND "
                            "kind = ?", (state, note, now(), claim_number, kind))
            if state == "approved":
                self.db.execute("INSERT OR REPLACE INTO approvals VALUES (?, ?, ?, ?)",
                                (claim_number, kind, actor, now()))
            else:
                self.db.execute("DELETE FROM approvals WHERE claim_number = ? AND kind = ?", (claim_number, kind))
            self._audit(claim_number, actor, action, f"{kind}" + (f": {note}" if note else ""))

    def approvals(self, claim_number: str) -> dict[str, Approval]:
        return {r["kind"]: Approval(reviewer=r["reviewer"], at=datetime.fromisoformat(r["approved_at"]))
                for r in self._rows("SELECT * FROM approvals WHERE claim_number = ?", claim_number)}

    # Audit log --------------------------------------------------------------------------------------

    def _audit(self, claim_number: str, actor: str, action: str, detail: str) -> None:
        self.db.execute("INSERT INTO audit_events (claim_number, actor, action, detail, at) VALUES (?, ?, ?, ?, ?)",
                        (claim_number, actor, action, detail, now()))

    def audit(self, claim_number: str, actor: str, action: str, detail: str) -> None:
        with self.lock, self.db:
            self._audit(claim_number, actor, action, detail)

    def audit_log(self, claim_number: str) -> list[dict[str, Any]]:
        return self._rows("SELECT actor, action, detail, at FROM audit_events WHERE claim_number = ? ORDER BY id",
                          claim_number)
