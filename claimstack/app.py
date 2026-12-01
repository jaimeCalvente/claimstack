"""The whole service: the JSON API, the claim assistant, and the reviewer desk (static HTML, CSS and
JavaScript modules, no build step). Run it with:

    uv run uvicorn claimstack.app:app_from_env --factory --port 8170
"""

import asyncio
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from claimstack.api import Reviewer, create_app
from claimstack.assistant import AssistantContext, ask, make_runner
from claimstack.desk import Desk
from claimstack.highlight import highlights
from claimstack.ports import ClaudeError
from claimstack.settings import Settings, from_env

STATIC = Path(__file__).resolve().parent / "static"
PAGES = ["/", "/claims/{claim_number}", "/claims/{claim_number}/documents",
         "/claims/{claim_number}/documents/{doc_id:path}",
         "/claims/{claim_number}/review", "/claims/{claim_number}/package", "/claims/{claim_number}/assistant",
         "/claims/{claim_number}/search"]
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                               "font-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; "
                               "frame-ancestors 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "X-Frame-Options": "DENY",
}


class AssistantQuestion(Reviewer):
    question: str = Field(min_length=3, max_length=1000)


class Me(BaseModel):
    reviewer: str
    initials: str


def initials(name: str) -> str:
    return "".join(part[0] for part in name.split()[:2]).upper() or "?"


def suggested_questions(settings: Settings, claim_number: str) -> list[str]:
    """Offline, only the recorded questions have answers; with a real key any question works."""
    import json

    folder = settings.recordings / claim_number / "assistant"
    if not folder.exists():
        return []
    return [json.loads(p.read_text(encoding="utf-8"))["question"] for p in sorted(folder.glob("*.json"))]


def create_ui_app(settings: Settings) -> FastAPI:
    app = create_app(settings)
    service = app.state.service
    desk = Desk(settings.data_dir / "desk.db")
    runner = make_runner(settings)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    @app.get("/api/me")
    def me() -> Me:
        name = settings.reviewer or "Reviewer"
        return Me(reviewer=name, initials=initials(name))

    @app.get("/api/claims/{claim_number}/highlights/{doc_id:path}")
    def document_highlights(claim_number: str, doc_id: str) -> dict:
        claim = service.store.load_claim(claim_number)
        if claim is None:
            raise HTTPException(404, f"No claim {claim_number}")
        doc = next((d for d in claim.documents if d.id == doc_id), None)
        if doc is None or not doc.file_name.lower().endswith(".pdf"):
            return {}
        return highlights(service.folder(claim_number) / doc.file_name, claim.facts_of(doc_id))

    @app.get("/api/claims/{claim_number}/assistant/suggestions")
    def suggestions(claim_number: str) -> dict:
        service.overview(claim_number)
        return {"questions": suggested_questions(settings, claim_number), "offline": settings.claude != "anthropic"}

    @app.post("/api/claims/{claim_number}/assistant")
    async def assistant(claim_number: str, body: AssistantQuestion) -> dict:
        await asyncio.to_thread(service.overview, claim_number)
        context = AssistantContext(claim_number=claim_number, asked_by=body.reviewer, settings=settings,
                                   store=service.store, desk=desk)
        try:
            reply = await ask(runner, context, body.question)
        except ClaudeError as e:
            raise HTTPException(503, str(e)) from e
        return reply.model_dump()

    @app.get("/api/claims/{claim_number}/assistant-drafts")
    def assistant_drafts(claim_number: str) -> list[dict]:
        service.overview(claim_number)
        return desk.drafts(claim_number)

    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def page() -> FileResponse:
        return FileResponse(STATIC / "app.html", media_type="text/html")

    for path in PAGES:
        app.add_api_route(path, page, methods=["GET"], include_in_schema=False)
    return app


def app_from_env() -> FastAPI:
    return create_ui_app(from_env())
