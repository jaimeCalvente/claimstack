# claimstack-mcp: the claim file as MCP tools

`claimstack-mcp` exposes the claim file to Claude Desktop, Claude Code and the claim assistant over
the Model Context Protocol (Python `mcp` package, stdio transport). It opens the SQLite database
read-only, so no tool can change a claim: SQLite itself refuses writes on that connection, and
every tool is marked `readOnlyHint`.

| Tool | Returns |
|---|---|
| `list_claims` | claims with status and the amount still owed |
| `get_claim_header` | insured, property, date and cause of loss, policy number, carrier |
| `list_documents` | logical documents: id, kind, title, file, page range |
| `get_line_items` | estimate lines with room, description, RCV, depreciation, ACV and page |
| `get_payments` | payments from the ledger and scanned checks, with page |
| `get_reconciliation` | RCV, depreciation, ACV, deductible, payments, still owed, blocks, supplement candidates, sources |
| `search_claim_file` | keyword search over the claim's pages and the reference folder, with `cite_as` |
| `get_missing_documents` | document kinds the package still needs, and intake problems |
| `get_review_queue` | facts waiting for a reviewer, with the reason and page |

Every row carries a document id and page, so answers can cite them as
`[carrier_documents.pdf#1-2 p.1]`.

## Run it

The server reads the same `CLAIMSTACK_DATA_DIR` as the API, so start the API (or the demo) first so
there is a database:

```powershell
$env:CLAIMSTACK_SEED = "1"; uv run uvicorn claimstack.app:app_from_env --factory --port 8170
# in another terminal
uv run python -m claimstack.mcp_server
```

## Claude Code

From the repository folder (use full paths; on Windows they look like `D:\Dev\claimstack`):

```bash
claude mcp add --transport stdio --env CLAIMSTACK_DATA_DIR=/path/to/claimstack/data claimstack \
  -- uv run --directory /path/to/claimstack python -m claimstack.mcp_server
```

Add `--scope project` to share it through `.mcp.json`, or `--scope user` for every project. Then
ask, for example, "Using claimstack, how much is still owed on CLM-26-0871, with page references?"

## Claude Desktop

Add the server to `claude_desktop_config.json` (Settings, Developer, Edit Config) and restart
Claude Desktop:

```json
{
  "mcpServers": {
    "claimstack": {
      "command": "uv",
      "args": ["run", "--directory", "D:\\Dev\\claimstack", "python", "-m", "claimstack.mcp_server"],
      "env": { "CLAIMSTACK_DATA_DIR": "D:\\Dev\\claimstack\\data" }
    }
  }
}
```

`uv` must be on the PATH that Claude Desktop sees; otherwise give its full path as `command`.

## Tests

`tests/test_mcp_server.py` connects an MCP client to the server in-process and calls every tool,
checks that the database connection refuses writes, and starts the server as a real stdio
subprocess once.
