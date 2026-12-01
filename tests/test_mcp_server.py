import asyncio
import json
import os
import sqlite3
import sys

import pytest
from mcp import Client
from mcp.client.stdio import StdioServerParameters

from claimstack.mcp_server import build_index, build_server
from claimstack.pipeline import make_services
from claimstack.search import SearchIndex
from claimstack.service import ClaimService
from claimstack.settings import ROOT, from_env
from claimstack.store import Store
from tests.conftest import BENTON, CASTILLO, WHITAKER


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    data = tmp_path_factory.mktemp("mcp-data")
    settings = from_env({"CLAIMSTACK_DATA_DIR": str(data), "CLAIMSTACK_OCR": "off"})
    service = ClaimService(make_services(settings), Store(settings.db_path), SearchIndex())
    for number in (WHITAKER, CASTILLO, BENTON):
        service.import_folder(number, ROOT / "samples" / "claims" / number, "test")
    return data


@pytest.fixture(scope="module")
def server(data_dir):
    settings = from_env({"CLAIMSTACK_DATA_DIR": str(data_dir),
                         "CLAIMSTACK_REFERENCE_DIR": str(ROOT / "samples" / "reference")})
    store = Store(settings.db_path, read_only=True)
    return build_server(store, build_index(store, settings))


def call(server, name, **arguments):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(name, arguments)
    return asyncio.run(run())


def data(result):
    assert not result.is_error, result.content[0].text
    content = result.structured_content
    return content["result"] if set(content) == {"result"} else content


def test_every_tool_is_read_only(server):
    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools
    tools = asyncio.run(run())
    assert {t.name for t in tools} == {"list_claims", "list_documents", "get_line_items", "get_payments",
                                       "get_reconciliation", "search_claim_file", "get_missing_documents",
                                       "get_review_queue", "get_claim_header"}
    assert all(t.annotations.read_only_hint for t in tools)


def test_claims_reconciliation_and_rows_with_pages(server):
    claims = {c["claim_number"]: c for c in data(call(server, "list_claims"))}
    assert claims[WHITAKER]["still_owed"] == "4952.25"
    reconciliation = data(call(server, "get_reconciliation", claim_number=WHITAKER))
    assert reconciliation["still_owed"] == "4952.25" and reconciliation["summary_matches"]
    lines = data(call(server, "get_line_items", claim_number=WHITAKER))
    assert len(lines) == 17 and lines[0]["page"] == 2 and lines[0]["document_id"] == "WHITAKER_J_HAIL.pdf#1-4"
    payments = data(call(server, "get_payments", claim_number=WHITAKER))
    assert {p["check_number"] for p in payments} == {"50214"}


def test_search_returns_passages_to_cite(server):
    hits = data(call(server, "search_claim_file", claim_number=WHITAKER, query="windstorm hail deductible"))
    assert any(h["cite_as"] == "[carrier_documents.pdf#1-2 p.1]" for h in hits)


def test_missing_documents_and_review_queue(server):
    assert data(call(server, "get_missing_documents", claim_number=BENTON))["missing"] == ["policy_declarations"]
    queue = data(call(server, "get_review_queue", claim_number=CASTILLO))
    assert {f["check"] for f in queue} == {"quote_not_found", "value_mismatch"}


def test_unknown_claim_is_a_tool_error(server):
    result = call(server, "get_reconciliation", claim_number="CLM-00-0000")
    assert result.is_error and "No claim CLM-00-0000" in result.content[0].text


def test_the_database_is_opened_read_only(data_dir):
    store = Store(data_dir / "claimstack.db", read_only=True)
    with pytest.raises(sqlite3.OperationalError):
        store.db.execute("DELETE FROM facts")


def test_stdio_server_runs_as_a_subprocess(data_dir):
    params = StdioServerParameters(command=sys.executable, args=["-m", "claimstack.mcp_server"], cwd=str(ROOT),
                                   env=os.environ | {"CLAIMSTACK_DATA_DIR": str(data_dir)})

    async def run():
        async with Client(params) as client:
            result = await client.call_tool("get_claim_header", {"claim_number": WHITAKER})
            return json.loads(result.content[0].text)
    assert asyncio.run(run())["insured"] == "Jordan Whitaker"
