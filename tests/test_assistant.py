import asyncio

import claude_agent_sdk
import pytest
from claude_agent_sdk import AssistantMessage, ResultMessage, SystemMessage, TextBlock, ToolUseBlock

from claimstack.assistant import (
    AssistantContext,
    ScriptedRunner,
    SdkRunner,
    ask,
    check_citations,
    desk_tool,
)
from claimstack.desk import Desk
from claimstack.pipeline import make_services
from claimstack.ports import MissingRecording
from claimstack.search import SearchIndex
from claimstack.service import ClaimService
from claimstack.settings import ROOT, from_env
from claimstack.store import Store
from tests.conftest import BENTON, CASTILLO, WHITAKER


@pytest.fixture(scope="module")
def settings(tmp_path_factory):
    data = tmp_path_factory.mktemp("assistant-data")
    settings = from_env({"CLAIMSTACK_DATA_DIR": str(data), "CLAIMSTACK_OCR": "off",
                         "CLAIMSTACK_REFERENCE_DIR": str(ROOT / "samples" / "reference")})
    service = ClaimService(make_services(settings), Store(settings.db_path), SearchIndex())
    for number in (WHITAKER, CASTILLO, BENTON):
        service.import_folder(number, ROOT / "samples" / "claims" / number, "test")
    return settings


def context(settings, claim_number) -> AssistantContext:
    return AssistantContext(claim_number=claim_number, asked_by="Elena Ruiz", settings=settings,
                            store=Store(settings.db_path), desk=Desk(settings.data_dir / "desk.db"))


def run(runner, settings, claim_number, question):
    return asyncio.run(ask(runner, context(settings, claim_number), question))


DOCS = {"est.pdf#1-4": range(1, 5)}


def test_citations_must_point_at_real_pages():
    parts, removed = check_citations(
        "The RCV is $48,312.40 [est.pdf#1-4 p.4]. It owes $9.99 [est.pdf#1-4 p.9]. "
        "It owes $5,000. The roof was hit by hail. Still owed is $4,952.25 [reconciliation].", DOCS)
    assert [p.text for p in parts] == ["The RCV is $48,312.40.", "The roof was hit by hail.",
                                      "Still owed is $4,952.25."]
    assert parts[0].sources[0].page == 4 and parts[2].sources[0].document_id == "reconciliation"
    assert removed == ["It owes $9.99 [est.pdf#1-4 p.9].", "It owes $5,000."]


def test_recorded_run_uses_the_mcp_tools_and_cites_pages(settings):
    reply = run(ScriptedRunner(settings.recordings), settings, WHITAKER, "How much is still owed, and why?")
    assert reply.tools_used == ["mcp__claimstack__get_reconciliation"]
    assert reply.removed == [] and reply.drafts_saved == 0
    assert reply.parts[0].text == "The carrier still owes $4,952.25 on the actual cash value."
    assert {s.document_id for p in reply.parts for s in p.sources} >= {"payments.csv#1-1", "WHITAKER_J_HAIL.pdf#1-4"}


def test_a_draft_goes_to_the_reviewer_and_an_uncited_figure_is_removed(settings):
    reply = run(ScriptedRunner(settings.recordings), settings, CASTILLO,
                "Draft a supplement request for the overhead and profit and the rear gutter.")
    assert reply.drafts_saved == 1
    assert reply.removed == ["That would bring the claim to about $21,000."]
    drafts = Desk(settings.data_dir / "desk.db").drafts(CASTILLO)
    assert drafts[0]["state"] == "waiting_for_review" and drafts[0]["asked_by"] == "Elena Ruiz"
    audit = Store(settings.db_path).audit_log(CASTILLO)
    assert audit[-1]["actor"] == "claim assistant" and audit[-1]["action"] == "save_draft"


def test_unrecorded_question_offline(settings):
    with pytest.raises(MissingRecording):
        run(ScriptedRunner(settings.recordings), settings, BENTON, "Who installed the roof?")


def test_sdk_options_allow_only_the_claim_tools(settings):
    options = SdkRunner().options(context(settings, WHITAKER))
    assert options.tools == [] and options.setting_sources == [] and options.permission_mode == "dontAsk"
    assert options.allowed_tools == ["mcp__claimstack__*", "mcp__desk__save_draft_for_review"]
    server = options.mcp_servers["claimstack"]
    assert server["args"] == ["-m", "claimstack.mcp_server"]
    assert server["env"]["CLAIMSTACK_DATA_DIR"] == str(settings.data_dir.resolve())
    assert options.mcp_servers["desk"]["type"] == "sdk"
    assert options.model == "claude-opus-5-5" and options.effort == "medium"


def test_desk_tool_saves_and_never_sends(settings):
    result = asyncio.run(desk_tool(context(settings, BENTON)).handler({"title": "Letter", "body": "Draft body"}))
    assert '"sent": false' in result["content"][0]["text"]


def fake_query(messages):
    async def query(*, prompt, options=None, transport=None):
        assert "Claim CLM-26-0871" in prompt and options.tools == []
        for message in messages:
            yield message
    return query


def test_sdk_messages_become_a_checked_reply(settings, monkeypatch):
    monkeypatch.setattr(claude_agent_sdk, "query", fake_query([
        SystemMessage(subtype="init", data={"mcp_servers": [{"name": "claimstack", "status": "connected"}]}),
        AssistantMessage(content=[ToolUseBlock(id="t1", name="mcp__claimstack__get_reconciliation",
                                               input={"claim_number": WHITAKER})], model="claude-opus-5-5"),
        AssistantMessage(content=[TextBlock(text="Still owed: $4,952.25 [reconciliation].")], model="claude-opus-5-5"),
        ResultMessage(subtype="success", duration_ms=10, duration_api_ms=8, is_error=False, num_turns=2,
                      session_id="s1", total_cost_usd=0.042),
    ]))
    reply = run(SdkRunner(), settings, WHITAKER, "How much is still owed?")
    assert reply.tools_used == ["mcp__claimstack__get_reconciliation"] and reply.cost_usd == 0.042
    assert reply.parts[0].text == "Still owed: $4,952.25." and reply.error is None


def test_sdk_run_stops_when_the_claim_tools_do_not_connect(settings, monkeypatch):
    monkeypatch.setattr(claude_agent_sdk, "query", fake_query([
        SystemMessage(subtype="init", data={"mcp_servers": [{"name": "claimstack", "status": "failed"}]}),
        AssistantMessage(content=[TextBlock(text="I guessed $1.")], model="claude-opus-5-5"),
    ]))
    reply = run(SdkRunner(), settings, WHITAKER, "How much is still owed?")
    assert reply.error == "The claim-file tools did not connect: claimstack" and reply.parts == []
