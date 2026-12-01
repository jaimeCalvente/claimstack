"""Google Workspace connectors behind the same ports as the local ones: a Drive folder of claim
folders (ClaimSource), reviewer notifications by Gmail (Notifier), and a payment ledger kept in a
Google Sheet, written into the claim folder as payments.csv so intake reads it like any ledger.

Each class takes a service object from google-api-python-client, so tests pass fakes. The real
services come from build_service(), which needs `uv sync --extra google` and a service account key.
"""

import base64
import csv
import io
from email.message import EmailMessage
from pathlib import Path
from typing import Any

FOLDER = "application/vnd.google-apps.folder"
NATIVE = "application/vnd.google-apps."  # Google Docs, Sheets...: no file bytes to download
SCOPES = {
    "drive": ["https://www.googleapis.com/auth/drive.readonly"],
    "gmail": ["https://www.googleapis.com/auth/gmail.send"],
    "sheets": ["https://www.googleapis.com/auth/spreadsheets.readonly"],
}
VERSIONS = {"drive": "v3", "gmail": "v1", "sheets": "v4"}


def build_service(api: str, key_file: Path, subject: str | None = None) -> Any:
    """A service for drive, gmail or sheets, authorised with a service account key. For Gmail, subject is
    the mailbox the service account sends as (domain-wide delegation)."""
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    credentials = service_account.Credentials.from_service_account_file(str(key_file), scopes=SCOPES[api])
    if subject:
        credentials = credentials.with_subject(subject)
    return build(api, VERSIONS[api], credentials=credentials, cache_discovery=False)


def _quoted(value: str) -> str:
    return "'" + value.replace("\\", "\\\\").replace("'", "\\'") + "'"


class DriveClaimSource:
    """A Drive folder whose subfolders are claims named by claim number. Files are copied into a local
    cache folder, because the pipeline reads files from disk."""

    def __init__(self, service: Any, root_folder_id: str, cache: Path):
        self.service = service
        self.root = root_folder_id
        self.cache = cache

    def _list(self, query: str) -> list[dict[str, str]]:
        found, token = [], None
        while True:
            page = self.service.files().list(
                q=query, fields="nextPageToken, files(id, name, mimeType)", pageSize=100, pageToken=token,
                supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
            found += page.get("files", [])
            token = page.get("nextPageToken")
            if not token:
                return found

    def _folders(self) -> list[dict[str, str]]:
        return self._list(f"{_quoted(self.root)} in parents and mimeType = {_quoted(FOLDER)} and trashed = false")

    def claim_numbers(self) -> list[str]:
        return sorted(f["name"] for f in self._folders())

    def files(self, claim_number: str) -> list[Path]:
        folder = next((f for f in self._folders() if f["name"] == claim_number), None)
        if folder is None:
            raise FileNotFoundError(f"No Drive folder named {claim_number}")
        target = self.cache / claim_number
        target.mkdir(parents=True, exist_ok=True)
        paths = []
        for item in self._list(f"{_quoted(folder['id'])} in parents and trashed = false"):
            name = Path(item["name"]).name
            if item["mimeType"].startswith(NATIVE) or not name or name.startswith("."):
                continue  # folders, Google Docs and odd names are skipped
            data = self.service.files().get_media(fileId=item["id"]).execute()
            (target / name).write_bytes(data)
            paths.append(target / name)
        return sorted(paths, key=lambda p: p.name)


class GmailNotifier:
    """Tells the review team that a claim needs them. It only ever writes to the configured address."""

    def __init__(self, service: Any, sender: str, to: str):
        self.service = service
        self.sender = sender
        self.to = to

    def notify(self, claim_number: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = self.to
        message["Subject"] = f"[{claim_number}] {subject}"
        message.set_content(body)
        raw = base64.urlsafe_b64encode(message.as_bytes()).decode("ascii")
        self.service.users().messages().send(userId="me", body={"raw": raw}).execute()


class SheetsPaymentLedger:
    """A payment ledger kept in a Google Sheet: first row headers (date, payer, amount, ...)."""

    def __init__(self, service: Any, spreadsheet_id: str, cell_range: str = "Payments!A1:G"):
        self.service = service
        self.spreadsheet_id = spreadsheet_id
        self.range = cell_range

    def rows(self) -> list[list[str]]:
        result = self.service.spreadsheets().values().get(spreadsheetId=self.spreadsheet_id, range=self.range,
                                                          valueRenderOption="FORMATTED_VALUE").execute()
        return [[str(cell) for cell in row] for row in result.get("values", []) if any(row)]

    def write_csv(self, folder: Path, name: str = "payments.csv") -> Path:
        out = io.StringIO()
        csv.writer(out, lineterminator="\n").writerows(self.rows())
        path = folder / name
        path.write_text(out.getvalue(), encoding="utf-8", newline="\n")
        return path
