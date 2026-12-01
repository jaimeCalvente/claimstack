# Connectors

The pipeline talks to the outside world through small ports in `claimstack/ports.py`. Each has a
local implementation used by the tests and the demo, and Google Workspace implementations written
against the official `google-api-python-client`.

| Port | Local | Google |
|---|---|---|
| `ClaimSource`: where claim folders come from | `LocalFolder` (a folder of claim folders) | `DriveClaimSource`: a Drive folder whose subfolders are claims; files are copied to a local cache |
| `Notifier`: telling reviewers a claim needs them | `LogNotifier` (JSON lines in a file) | `GmailNotifier`: one email to the configured review address |
| Payment ledger | `payments.csv` in the claim folder | `SheetsPaymentLedger`: reads a sheet and writes `payments.csv` into the claim folder |

The Google classes take a service object, so `tests/test_gworkspace.py` passes fakes shaped like the
client library. Real services come from `build_service()`:

```powershell
uv sync --extra google
```

```python
from pathlib import Path
from claimstack.gworkspace import DriveClaimSource, GmailNotifier, SheetsPaymentLedger, build_service

key = Path("service-account.json")  # keep it out of the repository
source = DriveClaimSource(build_service("drive", key), root_folder_id="<folder id>", cache=Path("data/drive"))
notifier = GmailNotifier(build_service("gmail", key, subject="claims@firm.example"), "claims@firm.example",
                         "review@firm.example")
ledger = SheetsPaymentLedger(build_service("sheets", key), spreadsheet_id="<sheet id>")
```

- Drive uses the read-only scope; share the claims folder with the service account.
- Gmail needs domain-wide delegation for the `gmail.send` scope, with `subject` set to the sending
  mailbox. The notifier only writes to the one review address it was given.
- Sheets uses the read-only scope; the first row holds the column names (`date`, `payer`, `amount`,
  `reference`, `check_number`).

Verified: request shapes against the client library's bundled discovery documents (no network), and
the adapters against fakes. Not verified: calls to real Google accounts.
