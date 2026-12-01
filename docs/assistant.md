# The claim assistant

An adjuster asks a question about one claim ("How much is still owed, and why?", "Draft a supplement
request for the rear gutter"). The assistant runs on the Claude Agent SDK (`claude-agent-sdk`),
looks things up only through the read-only `claimstack-mcp` tools, and answers with page citations.

## What it can and cannot do

- **Tools:** the `claimstack` MCP server (stdio, read-only) and one in-process tool,
  `save_draft_for_review`, which adds a draft to the reviewer desk. `tools=[]` removes every built-in
  Claude Code tool (no shell, no file access, no web), `permission_mode="dontAsk"` refuses anything
  not in `allowed_tools`, and `setting_sources=[]` ignores Claude Code settings on the machine.
- **Never sends anything.** Drafts wait in the review queue (`assistant_drafts` in `desk.db`) with
  the person who asked; the audit log records each one.
- **Citations are checked by code.** Each sentence must cite `[document id p.N]` for a page that
  exists, or `[reconciliation]` for a figure worked out in code. A sentence with a figure and no valid
  citation, or a citation to a page that does not exist, is removed and reported.
- **Limits:** 12 turns and USD 1.00 per question (`max_budget_usd`), model and effort from
  `CLAIMSTACK_MODEL_ASSISTANT` and `CLAIMSTACK_EFFORT_ASSISTANT` (defaults `claude-opus-5-5`, `medium`).

## Offline and real runs

`claimstack/assistant.py` puts the SDK behind a small `Runner` port:

- `ScriptedRunner` (default, `CLAIMSTACK_CLAUDE=recorded`) replays
  `fixtures/recorded/<claim>/assistant/<question>.json`. The recorded tool calls run for real against
  the MCP server (in-process) and the desk, so the tools, the draft saving and the citation check are
  all exercised. Only the recorded questions have answers; the UI offers them as suggestions.
- `SdkRunner` (`CLAIMSTACK_CLAUDE=anthropic`) calls `claude_agent_sdk.query()`, which drives the
  bundled Claude Code CLI. It needs `ANTHROPIC_API_KEY` (or a Claude login) and costs money.

## What is verified and what is not

Verified offline: the options passed to the SDK (no built-in tools, only the claim tools allowed, the
MCP server command and data folder), the mapping of the SDK's message types (`SystemMessage`,
`AssistantMessage`, `TextBlock`, `ToolUseBlock`, `ResultMessage`) to the reply, stopping when the MCP
server fails to connect, the desk tool, the citation check, and the full recorded runs.

Verified once by hand, with no prompt sent: `ClaudeSDKClient` with these options and a deliberately
invalid API key in an empty config folder starts the bundled CLI, which connects the `claimstack` stdio
server (9 tools) and the in-process `desk` server (1 tool); `get_mcp_status()` reports both connected.

Not verified without a key: Claude calling the tools during a real run, how well it cites pages in
practice, and the real cost per question.
