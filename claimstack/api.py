"""The JSON API the reviewer UI uses. Run it with:

    uv run uvicorn claimstack.api:app_from_env --factory --port 8170
"""

import tempfile
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path

import pypdfium2
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from PIL import Image, ImageDraw, ImageFont
from pydantic import BaseModel, Field

from claimstack.local import LocalFolder
from claimstack.pdftext import PDFIUM_LOCK
from claimstack.pipeline import make_services
from claimstack.search import SearchIndex
from claimstack.service import ClaimService, ServiceError
from claimstack.settings import Settings, from_env
from claimstack.store import Store

MAX_UPLOAD_BYTES = 30 * 1024 * 1024


class Reviewer(BaseModel):
    reviewer: str = Field(min_length=2, max_length=80)


class FactAction(Reviewer):
    fact_id: str


class FactCorrection(FactAction):
    value: str = Field(min_length=1, max_length=500)
    quote: str | None = Field(default=None, max_length=2000)


class FactRejection(FactAction):
    reason: str = Field(min_length=3, max_length=500)


class SectionEdit(Reviewer):
    paragraphs: list[list[str]] = Field(max_length=60)


class ChangeRequest(Reviewer):
    note: str = Field(min_length=3, max_length=2000)


class Query(BaseModel):
    query: str = Field(min_length=2, max_length=300)


class Question(Reviewer):
    question: str = Field(min_length=3, max_length=500)


DEMO_CLAIM = "CLM-26-0871"
DEMO_APPROVED = ("damage_summary", "reconciliation")


def text_image(text: str, width: int) -> Image.Image:
    """A plain picture of a text file's first lines, so a CSV ledger has a thumbnail too."""
    scale = width / 900
    image = Image.new("RGB", (width, int(width * 1.1)), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=max(9, int(17 * scale)))
    y = int(30 * scale)
    for line in text.splitlines()[:40]:
        draw.text((int(30 * scale), y), line[:110], fill=(40, 42, 46), font=font)
        y += int(26 * scale)
    return image


def seed(service: ClaimService, demo: bool) -> None:
    """Load the sample claims into an empty database. The demo also takes the demo claim through review:
    the scans confirmed, the package drafted and two sections approved, all in the audit log."""
    samples = LocalFolder(service.settings.samples_dir)
    for number in samples.claim_numbers():
        if service.store.claim(number) is not None:
            continue
        service.import_folder(number, service.settings.samples_dir / number, "demo seed")
        if demo and number == DEMO_CLAIM:
            reviewer = service.settings.reviewer or "Demo reviewer"
            for group in service.review_queue(number):
                for fact in group["facts"]:
                    service.review_fact(number, "confirm", fact["id"], reviewer)
            service.draft(number, reviewer)
            for kind in DEMO_APPROVED:
                service.decide(number, kind, reviewer, approve=True)


def create_app(settings: Settings) -> FastAPI:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    index = SearchIndex(settings.data_dir / "search.db")
    service = ClaimService(make_services(settings), Store(settings.db_path), index)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings.reference_dir:
            index.add_reference(settings.reference_dir)
        if settings.seed in ("1", "demo"):
            seed(service, demo=settings.seed == "demo")
        yield

    app = FastAPI(title="Claimstack", lifespan=lifespan)
    app.state.service = service

    @app.exception_handler(ServiceError)
    async def service_error(request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=exc.status_code)

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "claude": settings.claude}

    @app.get("/api/claims")
    def list_claims() -> list[dict]:
        return service.claims()

    @app.post("/api/claims", status_code=201)
    async def upload_claim(claim_number: str = Form(..., pattern=r"^[A-Za-z0-9-]{3,40}$"),
                           reviewer: str = Form(..., min_length=2, max_length=80),
                           files: list[UploadFile] = File(...)) -> dict:
        if service.store.claim(claim_number):
            raise HTTPException(409, f"Claim {claim_number} already exists")
        with tempfile.TemporaryDirectory() as folder:
            for upload in files:
                name = Path(upload.filename or "").name
                data = await upload.read(MAX_UPLOAD_BYTES + 1)
                if not name or name.startswith(".") or len(data) > MAX_UPLOAD_BYTES:
                    raise HTTPException(400, f"Cannot accept the file {upload.filename!r}")
                (Path(folder) / name).write_bytes(data)
            return service.import_folder(claim_number, Path(folder), reviewer)

    @app.post("/api/claims/{claim_number}/reprocess")
    def reprocess(claim_number: str, body: Reviewer) -> dict:
        service.overview(claim_number)
        return service.process(claim_number, body.reviewer)

    @app.get("/api/claims/{claim_number}")
    def overview(claim_number: str) -> dict:
        return service.overview(claim_number)

    @app.get("/api/claims/{claim_number}/documents")
    def documents(claim_number: str) -> list[dict]:
        return service.documents(claim_number)

    @app.get("/api/claims/{claim_number}/documents/{doc_id:path}")
    def document(claim_number: str, doc_id: str) -> dict:
        return service.document(claim_number, doc_id)

    @app.get("/api/claims/{claim_number}/files/{name}")
    def original_file(claim_number: str, name: str) -> FileResponse:
        return FileResponse(service.file_path(claim_number, name))

    @app.get("/api/claims/{claim_number}/files/{name}/pages/{page}.png")
    def page_image(claim_number: str, name: str, page: int, width: int = 900) -> Response:
        path = service.file_path(claim_number, name)
        width = max(120, min(width, 1800))
        if path.suffix.lower() == ".pdf":
            with PDFIUM_LOCK:
                document = pypdfium2.PdfDocument(path)
                try:
                    if not 1 <= page <= len(document):
                        raise HTTPException(404, f"No page {page}")
                    pdf_page = document[page - 1]
                    image = pdf_page.render(scale=width / pdf_page.get_width()).to_pil()
                finally:
                    document.close()
        elif path.suffix.lower() in (".jpg", ".jpeg", ".png") and page == 1:
            with Image.open(path) as photo:
                image = photo.copy()
            image.thumbnail((width, width * 2))
        elif path.suffix.lower() in (".csv", ".txt") and page == 1:
            image = text_image(path.read_text(encoding="utf-8-sig"), width)
        else:
            raise HTTPException(404, "No image for this file")
        buffer = BytesIO()
        image.convert("RGB").save(buffer, "PNG")
        return Response(buffer.getvalue(), media_type="image/png")

    @app.get("/api/claims/{claim_number}/review")
    def review_queue(claim_number: str) -> list[dict]:
        return service.review_queue(claim_number)

    @app.post("/api/claims/{claim_number}/facts/confirm")
    def confirm_fact(claim_number: str, body: FactAction) -> dict:
        return service.review_fact(claim_number, "confirm", body.fact_id, body.reviewer)

    @app.post("/api/claims/{claim_number}/facts/correct")
    def correct_fact(claim_number: str, body: FactCorrection) -> dict:
        return service.review_fact(claim_number, "correct", body.fact_id, body.reviewer, value=body.value,
                                   quote=body.quote)

    @app.post("/api/claims/{claim_number}/facts/reject")
    def reject_fact(claim_number: str, body: FactRejection) -> dict:
        return service.review_fact(claim_number, "reject", body.fact_id, body.reviewer, reason=body.reason)

    @app.get("/api/claims/{claim_number}/reconciliation")
    def reconciliation(claim_number: str) -> dict:
        return service.reconciliation(claim_number)

    @app.get("/api/claims/{claim_number}/line-items")
    def line_items(claim_number: str) -> list[dict]:
        service.overview(claim_number)
        return service.store.line_items(claim_number)

    @app.get("/api/claims/{claim_number}/payments")
    def payments(claim_number: str) -> list[dict]:
        service.overview(claim_number)
        return service.store.payments(claim_number)

    @app.post("/api/claims/{claim_number}/search")
    def search(claim_number: str, body: Query) -> list[dict]:
        return [{"document_id": p.document_id, "file": p.file, "page": p.page, "title": p.title, "text": p.text,
                 "reference": p.claim != claim_number} for p in service.search(claim_number, body.query)]

    @app.post("/api/claims/{claim_number}/ask")
    def ask(claim_number: str, body: Question) -> dict:
        result = service.ask(claim_number, body.question, body.reviewer)
        return result.model_dump() | {"text": result.text}

    @app.post("/api/claims/{claim_number}/drafts")
    def draft(claim_number: str, body: Reviewer) -> list[dict]:
        return service.draft(claim_number, body.reviewer)

    @app.get("/api/claims/{claim_number}/sections")
    def sections(claim_number: str) -> list[dict]:
        return service.sections(claim_number)

    @app.post("/api/claims/{claim_number}/sections/{kind}/approve")
    def approve(claim_number: str, kind: str, body: Reviewer) -> dict:
        return service.decide(claim_number, kind, body.reviewer, approve=True)

    @app.post("/api/claims/{claim_number}/sections/{kind}/request-changes")
    def request_changes(claim_number: str, kind: str, body: ChangeRequest) -> dict:
        return service.decide(claim_number, kind, body.reviewer, approve=False, note=body.note)

    @app.post("/api/claims/{claim_number}/sections/{kind}/edit")
    def edit_section(claim_number: str, kind: str, body: SectionEdit) -> dict:
        return service.edit_section(claim_number, kind, body.reviewer, body.paragraphs)

    @app.post("/api/claims/{claim_number}/package")
    def issue_package(claim_number: str, body: Reviewer) -> dict:
        path = service.issue_package(claim_number, body.reviewer)
        return {"file": path.name, "bytes": path.stat().st_size, "url": f"/api/claims/{claim_number}/package.pdf"}

    @app.get("/api/claims/{claim_number}/package.pdf")
    def package_pdf(claim_number: str) -> FileResponse:
        return FileResponse(service.package_path(claim_number), media_type="application/pdf",
                            filename=f"{claim_number}-package.pdf")

    @app.get("/api/claims/{claim_number}/audit")
    def audit(claim_number: str) -> list[dict]:
        service.overview(claim_number)
        return service.store.audit_log(claim_number)

    return app


def app_from_env() -> FastAPI:
    return create_app(from_env())
