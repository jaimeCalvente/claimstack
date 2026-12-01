"""Local implementations of the connector ports: a folder of claim folders, and notifications
written to a log file. Google Drive and Gmail adapters implement the same ports."""

import json
from datetime import UTC, datetime
from pathlib import Path


class LocalFolder:
    """Each subfolder is a claim, named by its claim number."""

    def __init__(self, root: Path):
        self.root = root

    def claim_numbers(self) -> list[str]:
        return sorted(p.name for p in self.root.iterdir() if p.is_dir()) if self.root.exists() else []

    def files(self, claim_number: str) -> list[Path]:
        folder = self.root / claim_number
        # Sorted by name as a plain string, so the order is the same on Windows and Linux.
        files = (p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
        return sorted(files, key=lambda p: p.name)


class LogNotifier:
    """Appends one JSON line per notification. Good enough until a mail adapter is configured."""

    def __init__(self, path: Path):
        self.path = path

    def notify(self, claim_number: str, subject: str, body: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        entry = {"at": datetime.now(UTC).isoformat(timespec="seconds"), "claim": claim_number, "subject": subject,
                 "body": body}
        with self.path.open("a", encoding="utf-8") as log:
            log.write(json.dumps(entry) + "\n")
