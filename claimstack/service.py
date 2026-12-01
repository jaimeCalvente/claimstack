"""What the API does, without HTTP: import a claim, review facts, ask questions, draft, approve and
issue the package. Every change goes through the store's audit log."""

import json
import shutil
from pathlib import Path
from typing import Any

from claimstack import ledger, review
from claimstack.answer import Answer, answer
from claimstack.draft import SECTION_TITLES, DraftBlocked, draft_package, edit_section
from claimstack.local import LocalFolder
from claimstack.models import NEEDS_REVIEW, ClaimFile, DocKind, Fact
from claimstack.package import PackageNotReady, build_package
from claimstack.pipeline import Services, process_claim, status
from claimstack.ports import ClaudeError
from claimstack.reconcile import reconcile
from claimstack.search import Passage, SearchIndex
from claimstack.store import Store


class ServiceError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class ClaimService:
    def __init__(self, services: Services, store: Store, index: SearchIndex):
        self.services = services
        self.settings = services.settings
        self.store = store
        self.index = index

    def folder(self, claim_number: str) -> Path:
        return self.settings.data_dir / "claims" / claim_number

    def _claim(self, claim_number: str) -> ClaimFile:
        claim = self.store.load_claim(claim_number)
        if claim is None:
            raise ServiceError(404, f"No claim {claim_number}")
        return claim

    # Import -----------------------------------------------------------------------------------------

    def import_folder(self, claim_number: str, source: Path, actor: str) -> dict[str, Any]:
        folder = self.folder(claim_number)
        folder.mkdir(parents=True, exist_ok=True)
        for path in sorted(source.iterdir()):
            if path.is_file():
                shutil.copyfile(path, folder / path.name)
        return self.process(claim_number, actor, "import")

    def process(self, claim_number: str, actor: str, action: str = "reprocess") -> dict[str, Any]:
        folder = self.folder(claim_number)
        paths = LocalFolder(folder.parent).files(claim_number) if folder.exists() else []
        if not paths:
            raise ServiceError(400, f"No files for claim {claim_number}")
        claim = process_claim(self.services, claim_number, paths)
        result = reconcile(claim)
        self.store.save_claim(claim, folder, result, status(claim, result), actor, action)
        self.store.clear_sections(claim_number, actor, "the claim file was read again")
        self.index.add_claim(claim)
        return self.overview(claim_number)

    # Reading --------------------------------------------------------------------------------------

    def overview(self, claim_number: str) -> dict[str, Any]:
        claim = self._claim(claim_number)
        row = self.store.claim(claim_number)
        result = self.store.reconciliation(claim_number)
        pending = claim.needs_review()
        return {
            "claim_number": claim_number,
            "status": row["status"],
            "header": ledger.header(claim),
            "counts": {"files": len(claim.files), "documents": len(claim.documents), "facts": len(claim.facts),
                       "facts_to_review": len(pending),
                       "documents_to_review": len({f.document_id for f in pending})},
            "reconciliation": result.model_dump(mode="json", exclude={"checks", "sources"})
            | {"summary_matches": result.summary_matches},
            "problems": claim.problems,
            "sections": [{"kind": s["kind"], "title": s["title"], "state": s["state"], "approved_by": s["reviewer"],
                          "approved_at": s["approved_at"]} for s in self.store.sections(claim_number)],
            "updated_at": row["updated_at"],
        }

    def claims(self) -> list[dict[str, Any]]:
        out = []
        for row in self.store.claims():
            result = self.store.reconciliation(row["claim_number"])
            out.append({k: row[k] for k in ("claim_number", "insured", "property_address", "date_of_loss", "status",
                                            "updated_at")}
                       | {"still_owed": None if result.still_owed is None else str(result.still_owed)})
        return out

    def documents(self, claim_number: str) -> list[dict[str, Any]]:
        claim = self._claim(claim_number)
        out = []
        for d in claim.documents:
            facts = claim.facts_of(d.id)
            checks: dict[str, int] = {}
            for f in facts:
                checks[f.check.value] = checks.get(f.check.value, 0) + 1
            extra: dict[str, Any] = {"checks": checks}
            if d.kind == DocKind.PHOTO:
                labels = {f.field: f.value for f in facts}
                extra["photo"] = {k: labels.get(k, "") for k in ("caption", "location", "damage_type", "lines",
                                                                 "taken_at")}
            if d.kind == DocKind.PAYMENT:
                extra["payments"] = len(ledger.records(claim, d.id, "payment"))
            out.append(d.model_dump(mode="json") | extra)
        return out

    def document(self, claim_number: str, doc_id: str) -> dict[str, Any]:
        claim = self._claim(claim_number)
        doc = next((d for d in claim.documents if d.id == doc_id), None)
        if doc is None:
            raise ServiceError(404, f"No document {doc_id}")
        source = claim.file(doc.file_name)
        pages = [p.model_dump() for p in source.pages if p.number in doc.pages]
        return doc.model_dump(mode="json") | {"media_type": source.media_type, "pages": pages,
                                              "facts": [f.model_dump(mode="json") for f in claim.facts_of(doc_id)]}

    def file_path(self, claim_number: str, name: str) -> Path:
        claim = self._claim(claim_number)
        if name not in {f.name for f in claim.files}:
            raise ServiceError(404, f"No file {name}")
        return self.folder(claim_number) / name

    def review_queue(self, claim_number: str) -> list[dict[str, Any]]:
        claim = self._claim(claim_number)
        groups: dict[str, list[Fact]] = {}
        for f in claim.facts:
            if f.check in NEEDS_REVIEW:
                groups.setdefault(f.document_id, []).append(f)
        return [{"document": claim.document(doc_id).model_dump(mode="json"),
                 "facts": [f.model_dump(mode="json") for f in facts]} for doc_id, facts in groups.items()]

    def reconciliation(self, claim_number: str) -> dict[str, Any]:
        self._claim(claim_number)
        result = self.store.reconciliation(claim_number)
        return result.model_dump(mode="json") | {"summary_matches": result.summary_matches}

    # Reviewer actions on facts ----------------------------------------------------------------------

    def review_fact(self, claim_number: str, action: str, fact_id: str, reviewer: str, value: str | None = None,
                    quote: str | None = None, reason: str | None = None) -> dict[str, Any]:
        claim = self._claim(claim_number)
        try:
            if action == "confirm":
                fact = review.confirm(claim, fact_id, reviewer)
            elif action == "correct":
                fact = review.correct(claim, fact_id, reviewer, value or "", quote)
            elif action == "reject":
                fact = review.reject(claim, fact_id, reviewer, reason or "no reason given")
            else:
                raise ServiceError(400, f"Unknown review action {action}")
        except review.ReviewError as e:
            raise ServiceError(404 if "No fact" in str(e) else 400, str(e)) from e
        result = reconcile(claim)
        state = status(claim, result)
        self.store.update_facts(claim, result, state, reviewer, f"fact_{action}",
                                f"{fact_id}: {fact.value!r}" + (f" ({fact.note})" if fact.note else ""))
        if self.store.sections(claim_number):
            self.store.clear_sections(claim_number, reviewer, f"{fact_id} changed after drafting")
        return {"fact": fact.model_dump(mode="json"), "status": state}

    # Questions --------------------------------------------------------------------------------------

    def search(self, claim_number: str, query: str) -> list[Passage]:
        self._claim(claim_number)
        return self.index.search(claim_number, query)

    def ask(self, claim_number: str, question: str, actor: str) -> Answer:
        self._claim(claim_number)
        try:
            result = answer(self.services.claude, self.settings, self.index, claim_number, question)
        except ClaudeError as e:
            raise ServiceError(503, str(e)) from e
        self.store.audit(claim_number, actor, "ask", question)
        return result

    # Drafting, approval and the package -------------------------------------------------------------

    def draft(self, claim_number: str, actor: str) -> list[dict[str, Any]]:
        claim = self._claim(claim_number)
        result = reconcile(claim)
        try:
            sections = draft_package(self.services.claude, self.settings, claim, result)
        except DraftBlocked as e:
            raise ServiceError(409, str(e)) from e
        except ClaudeError as e:
            raise ServiceError(503, str(e)) from e
        self.store.save_sections(claim_number, sections, actor)
        self.store.set_status(claim_number, "in_review" if all(s.passed for s in sections) else "drafting")
        return self.sections(claim_number)

    def sections(self, claim_number: str) -> list[dict[str, Any]]:
        self._claim(claim_number)
        out = []
        for row in self.store.sections(claim_number):
            body = row.pop("body")
            out.append(row | {"section": json.loads(body)})
        return out

    def decide(self, claim_number: str, kind: str, reviewer: str, approve: bool, note: str = "") -> dict[str, Any]:
        self._claim(claim_number)
        row = next((s for s in self.store.sections(claim_number) if s["kind"] == kind), None)
        if row is None:
            raise ServiceError(404, f"No drafted section {kind}")
        if approve and row["state"] == "rejected":
            raise ServiceError(409, f"{SECTION_TITLES.get(kind, kind)} failed its checks and cannot be approved")
        if approve:
            self.store.set_section_state(claim_number, kind, "approved", reviewer, "approve_section")
        else:
            self.store.set_section_state(claim_number, kind, "changes_requested", reviewer, "request_changes", note)
        self._package_status(claim_number)
        return self.overview(claim_number)

    def _package_status(self, claim_number: str) -> None:
        states = {s["state"] for s in self.store.sections(claim_number)}
        state = "approved" if states == {"approved"} else ("in_review" if states <= {"approved", "in_review"}
                                                          else "drafting")
        self.store.set_status(claim_number, state)

    def edit_section(self, claim_number: str, kind: str, reviewer: str, texts: list[list[str]]) -> dict[str, Any]:
        claim = self._claim(claim_number)
        section = next((s for s in self.store.section_models(claim_number) if s.kind == kind), None)
        if section is None:
            raise ServiceError(404, f"No drafted section {kind}")
        try:
            edited = edit_section(section, texts, claim, reconcile(claim))
        except ValueError as e:
            raise ServiceError(400, str(e)) from e
        self.store.replace_section(claim_number, edited, reviewer)
        self._package_status(claim_number)
        return next(s for s in self.sections(claim_number) if s["kind"] == kind)

    def issue_package(self, claim_number: str, reviewer: str) -> Path:
        claim = self._claim(claim_number)
        result = reconcile(claim)
        try:
            pdf = build_package(claim, result, self.store.section_models(claim_number),
                                self.store.approvals(claim_number), self.folder(claim_number))
        except PackageNotReady as e:
            raise ServiceError(409, str(e)) from e
        path = self.settings.data_dir / "packages" / f"{claim_number}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pdf)
        self.store.set_status(claim_number, "issued")
        self.store.audit(claim_number, reviewer, "issue_package", f"{path.name}, {len(pdf)} bytes")
        return path

    def package_path(self, claim_number: str) -> Path:
        path = self.settings.data_dir / "packages" / f"{claim_number}.pdf"
        if not path.exists():
            raise ServiceError(404, "The package has not been issued")
        return path
