"""claimstack-mcp: the claim file as read-only MCP tools, for Claude Desktop, Claude Code and the
claim assistant.

    uv run python -m claimstack.mcp_server        # stdio; reads CLAIMSTACK_DATA_DIR like the API

It opens the database read-only, so no tool can change a claim. Every row it returns carries the
document id and page it came from, so answers can cite them.
"""

from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from claimstack import ledger
from claimstack.draft import missing_kinds
from claimstack.models import NEEDS_REVIEW, ClaimFile
from claimstack.search import SearchIndex
from claimstack.settings import Settings, from_env
from claimstack.store import Store

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True,
                            open_world_hint=False)
INSTRUCTIONS = """\
Read-only tools over property insurance claim files. Every result names the document id and page \
it came from; cite them as [document id p.N]. Figures in get_reconciliation are worked out by code \
from checked facts; cite them as [reconciliation]."""


def build_index(store: Store, settings: Settings) -> SearchIndex:
    index = SearchIndex()
    for row in store.claims():
        claim = store.load_claim(row["claim_number"])
        if claim:
            index.add_claim(claim)
    if settings.reference_dir and settings.reference_dir.exists():
        index.add_reference(settings.reference_dir)
    return index


def build_server(store: Store, index: SearchIndex) -> MCPServer:
    server = MCPServer(name="claimstack-mcp", instructions=INSTRUCTIONS, version="0.1.0")

    def claim_file(claim_number: str) -> ClaimFile:
        claim = store.load_claim(claim_number)
        if claim is None:
            raise ToolError(f"No claim {claim_number}")
        return claim

    @server.tool(annotations=READ_ONLY)
    def list_claims() -> list[dict[str, Any]]:
        """The claims in the claim file, with status and the amount still owed."""
        out = []
        for row in store.claims():
            result = store.reconciliation(row["claim_number"])
            out.append({k: row[k] for k in ("claim_number", "insured", "property_address", "date_of_loss",
                                            "status")} | {"still_owed": None if result.still_owed is None
                                                          else str(result.still_owed)})
        return out

    @server.tool(annotations=READ_ONLY)
    def list_documents(claim_number: str) -> list[dict[str, Any]]:
        """The logical documents of a claim: id, kind, title, file and page range."""
        return [d.model_dump(mode="json") for d in claim_file(claim_number).documents]

    @server.tool(annotations=READ_ONLY)
    def get_line_items(claim_number: str) -> list[dict[str, Any]]:
        """Estimate line items with room, description, RCV, depreciation and ACV, each with its page."""
        claim_file(claim_number)
        return store.line_items(claim_number)

    @server.tool(annotations=READ_ONLY)
    def get_payments(claim_number: str) -> list[dict[str, Any]]:
        """Payments received, from the payment ledger and scanned checks, each with its page."""
        claim_file(claim_number)
        return store.payments(claim_number)

    @server.tool(annotations=READ_ONLY)
    def get_reconciliation(claim_number: str) -> dict[str, Any]:
        """RCV, depreciation, ACV, deductible, payments and the amount still owed, with sources, blocks
        and supplement candidates. Worked out in code from checked facts."""
        claim_file(claim_number)
        result = store.reconciliation(claim_number)
        return result.model_dump(mode="json") | {"summary_matches": result.summary_matches}

    @server.tool(annotations=READ_ONLY)
    def search_claim_file(claim_number: str, query: str) -> list[dict[str, Any]]:
        """Keyword search over the claim's pages and the firm's reference material. Each passage has the
        document id and page to cite."""
        claim_file(claim_number)
        return [{"document_id": p.document_id, "file": p.file, "page": p.page, "title": p.title, "text": p.text,
                 "cite_as": f"[{p.document_id} p.{p.page}]"} for p in index.search(claim_number, query)]

    @server.tool(annotations=READ_ONLY)
    def get_missing_documents(claim_number: str) -> dict[str, Any]:
        """Kinds of document the package needs that the claim file does not have, and intake problems."""
        claim = claim_file(claim_number)
        return {"missing": [k.value for k in missing_kinds(claim)], "problems": claim.problems}

    @server.tool(annotations=READ_ONLY)
    def get_review_queue(claim_number: str) -> list[dict[str, Any]]:
        """Facts waiting for a reviewer, with the reason and the page they are on."""
        claim = claim_file(claim_number)
        return [f.model_dump(mode="json") | {"document_title": claim.document(f.document_id).title}
                for f in claim.facts if f.check in NEEDS_REVIEW]

    @server.tool(annotations=READ_ONLY)
    def get_claim_header(claim_number: str) -> dict[str, Any]:
        """Insured, property, date and cause of loss, policy number and carrier, as read from the documents."""
        return ledger.header(claim_file(claim_number)) | {"claim_number": claim_number,
                                                          "status": store.claim(claim_number)["status"]}

    return server


def main() -> None:
    settings = from_env()
    if not settings.db_path.exists():
        raise SystemExit(f"No claim database at {settings.db_path}. Start the API with CLAIMSTACK_SEED=1 first, "
                         "or set CLAIMSTACK_DATA_DIR.")
    store = Store(settings.db_path, read_only=True)
    build_server(store, build_index(store, settings)).run()


if __name__ == "__main__":
    main()
