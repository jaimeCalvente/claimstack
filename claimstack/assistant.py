"""The claim assistant: an adjuster asks a question, Claude looks things up through the read-only
claimstack-mcp tools, and answers with citations. Its only other tool saves a draft to the reviewer
desk; it cannot send anything.

The Claude Agent SDK sits behind a small Runner port. SdkRunner calls the real SDK; ScriptedRunner
replays a recorded run (which tools were called, what Claude wrote) against the same MCP tools,
so the whole path runs offline in tests and the demo.
"""

import json
import re
import sys
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from mcp import Client
from pydantic import BaseModel

from claimstack.desk import Desk
from claimstack.mcp_server import build_index, build_server
from claimstack.ports import MissingRecording
from claimstack.settings import Settings
from claimstack.store import Store

SERVER = "claimstack"
DESK = "desk"
SAVE_TOOL = "save_draft_for_review"
SYSTEM = """\
You help a public adjuster with one property insurance claim. Look things up with the claimstack tools; \
never guess. Cite every fact right after it as [document id p.N], using the document ids and pages the \
tools return, or as [reconciliation] for figures from get_reconciliation. Never work money out yourself: \
take figures from get_reconciliation. If the claim file does not answer the question, say so.

You cannot send anything to anyone. When asked to draft something for the carrier or the insured, write it \
and save it with save_draft_for_review; a reviewer checks it before anything leaves the firm. Say that you \
saved it. Keep answers short and plain."""

CITATION = re.compile(r"\[(reconciliation|[^\[\]]+? p\.(\d+))\]")
FIGURE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?")
SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


@dataclass
class Text:
    text: str


@dataclass
class ToolCall:
    name: str
    input: dict[str, Any]


@dataclass
class Finished:
    cost_usd: float | None = None
    error: str | None = None


Event = Text | ToolCall | Finished


@dataclass
class AssistantContext:
    claim_number: str
    asked_by: str
    settings: Settings
    store: Store
    desk: Desk


class Runner(Protocol):
    def run(self, question: str, context: AssistantContext) -> AsyncIterator[Event]: ...


def save_draft(context: AssistantContext, title: str, body: str) -> dict[str, Any]:
    """The assistant's one write: a draft for the reviewer queue."""
    draft_id = context.desk.save(context.claim_number, title, body, context.asked_by)
    context.store.audit(context.claim_number, "claim assistant", "save_draft",
                        f"draft {draft_id} for the reviewer, asked by {context.asked_by}: {title}")
    return {"saved": draft_id, "state": "waiting for a reviewer", "sent": False}


def prompt_for(question: str, context: AssistantContext) -> str:
    return f"Claim {context.claim_number}. Question from {context.asked_by}: {question}"


def desk_tool(context: AssistantContext):
    """save_draft_for_review as an in-process SDK tool."""
    from claude_agent_sdk import tool

    @tool(SAVE_TOOL, "Save a draft (letter, email or supplement request) for a reviewer to check. Nothing is "
                     "sent.", {"title": str, "body": str})
    async def save_draft_tool(args: dict[str, Any]) -> dict[str, Any]:
        result = save_draft(context, args["title"], args["body"])
        return {"content": [{"type": "text", "text": json.dumps(result)}]}

    return save_draft_tool


class SdkRunner:
    """Runs the question through the Claude Agent SDK. Needs ANTHROPIC_API_KEY (or a Claude login)."""

    def options(self, context: AssistantContext):
        from claude_agent_sdk import ClaudeAgentOptions, create_sdk_mcp_server

        settings = context.settings
        step = settings.step("assistant")
        server_env = {"CLAIMSTACK_DATA_DIR": str(settings.data_dir.resolve())}
        if settings.reference_dir:
            server_env["CLAIMSTACK_REFERENCE_DIR"] = str(settings.reference_dir.resolve())
        return ClaudeAgentOptions(
            system_prompt=SYSTEM,
            model=step.model,
            effort=step.effort,
            thinking={"type": "adaptive"},
            tools=[],  # no built-in tools: no shell, no files, no web
            mcp_servers={
                SERVER: {"type": "stdio", "command": sys.executable, "args": ["-m", "claimstack.mcp_server"],
                         "env": server_env},
                DESK: create_sdk_mcp_server(name=DESK, tools=[desk_tool(context)]),
            },
            allowed_tools=[f"mcp__{SERVER}__*", f"mcp__{DESK}__{SAVE_TOOL}"],
            permission_mode="dontAsk",  # anything not allowed above is refused, never prompted
            setting_sources=[],  # ignore any Claude Code settings on this machine
            max_turns=12,
            max_budget_usd=1.0,
            cwd=str(Path(__file__).resolve().parent.parent),
            env={"CLAUDE_AGENT_SDK_CLIENT_APP": "claimstack/0.1"},
        )

    async def run(self, question: str, context: AssistantContext) -> AsyncIterator[Event]:
        from claude_agent_sdk import (
            AssistantMessage,
            ClaudeSDKError,
            ResultMessage,
            SystemMessage,
            TextBlock,
            ToolUseBlock,
            query,
        )

        try:
            async for message in query(prompt=prompt_for(question, context), options=self.options(context)):
                if isinstance(message, SystemMessage) and message.subtype == "init":
                    failed = [s.get("name") for s in message.data.get("mcp_servers", [])
                              if s.get("status") in ("failed", "needs-auth")]
                    if failed:
                        yield Finished(error=f"The claim-file tools did not connect: {', '.join(failed)}")
                        return
                elif isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            yield Text(block.text)
                        elif isinstance(block, ToolUseBlock):
                            yield ToolCall(block.name, block.input)
                elif isinstance(message, ResultMessage):
                    error = ("; ".join(message.errors or []) or message.subtype) if message.is_error else None
                    yield Finished(cost_usd=message.total_cost_usd, error=error)
        except ClaudeSDKError as e:
            yield Finished(error=f"The claim assistant could not run: {e}")


class ScriptedRunner:
    """Replays fixtures/recorded/<claim>/assistant/<question>.json: the tool calls run for real against
    the claimstack-mcp tools and the desk, and the recorded text is returned as Claude's."""

    def __init__(self, recordings: Path):
        self.recordings = recordings

    async def run(self, question: str, context: AssistantContext) -> AsyncIterator[Event]:
        path = self.recordings / f"{assistant_key(context.claim_number, question)}.json"
        if not path.exists():
            raise MissingRecording("No recorded assistant run for this question. Offline, try one of the "
                                   "suggested questions; set CLAIMSTACK_CLAUDE=anthropic to ask anything.")
        script = json.loads(path.read_text(encoding="utf-8"))
        store = Store(context.settings.db_path, read_only=True)
        server = build_server(store, build_index(store, context.settings))
        async with Client(server) as client:
            for step in script["steps"]:
                if "text" in step:
                    yield Text(step["text"])
                elif step["tool"] == SAVE_TOOL:
                    yield ToolCall(f"mcp__{DESK}__{SAVE_TOOL}", step["input"])
                    save_draft(context, step["input"]["title"], step["input"]["body"])
                else:
                    yield ToolCall(f"mcp__{SERVER}__{step['tool']}", step["input"])
                    await client.call_tool(step["tool"], step["input"])
        yield Finished(cost_usd=None)


def assistant_key(claim_number: str, question: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", question.lower()).strip("-")[:60].rstrip("-")
    return f"{claim_number}/assistant/{slug}"


class Source(BaseModel):
    document_id: str
    page: int | None = None


class ReplyPart(BaseModel):
    text: str
    sources: list[Source] = []


class AssistantReply(BaseModel):
    question: str
    parts: list[ReplyPart]
    removed: list[str] = []  # sentences dropped: a figure with no valid citation, or a citation to nothing
    tools_used: list[str] = []
    drafts_saved: int = 0
    cost_usd: float | None = None
    error: str | None = None


def check_citations(text: str, documents: dict[str, range]) -> tuple[list[ReplyPart], list[str]]:
    """Keep sentences whose citations point at real pages; drop figures that cite nothing."""
    kept, removed = [], []
    for sentence in (s.strip() for s in SENTENCE.split(text.strip())):
        if not sentence:
            continue
        sources, bad = [], False
        for match in CITATION.finditer(sentence):
            if match.group(1) == "reconciliation":
                sources.append(Source(document_id="reconciliation"))
                continue
            doc_id, page = match.group(1).rsplit(" p.", 1)[0], int(match.group(2))
            if doc_id in documents and page in documents[doc_id]:
                sources.append(Source(document_id=doc_id, page=page))
            else:
                bad = True
        bare = CITATION.sub("", sentence)
        if bad or (not sources and FIGURE.search(bare.replace("CLM-", ""))):
            removed.append(sentence)
            continue
        kept.append(ReplyPart(text=" ".join(bare.split()).replace(" .", ".").replace(" ,", ","), sources=sources))
    return kept, removed


async def ask(runner: Runner, context: AssistantContext, question: str) -> AssistantReply:
    texts, tools, cost, error = [], [], None, None
    async for event in runner.run(question, context):
        if isinstance(event, Text):
            texts.append(event.text)
        elif isinstance(event, ToolCall):
            tools.append(event.name)
        else:
            cost, error = event.cost_usd, event.error
    claim = context.store.load_claim(context.claim_number)
    documents = {d.id: d.pages for d in claim.documents} if claim else {}
    parts, removed = check_citations("\n".join(texts), documents)
    return AssistantReply(question=question, parts=parts, removed=removed, tools_used=tools,
                          drafts_saved=tools.count(f"mcp__{DESK}__{SAVE_TOOL}"), cost_usd=cost, error=error)


def make_runner(settings: Settings) -> Runner:
    return SdkRunner() if settings.claude == "anthropic" else ScriptedRunner(settings.recordings)
