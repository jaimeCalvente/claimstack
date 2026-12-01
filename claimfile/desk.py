"""The reviewer desk's in-tray for things the claim assistant drafts. The assistant can only add a
draft here; nothing in this module sends anything anywhere."""

import sqlite3
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS assistant_drafts (
    id INTEGER PRIMARY KEY AUTOINCREMENT, claim_number TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
    asked_by TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'waiting_for_review', created_at TEXT NOT NULL);
"""
MAX_BODY = 20_000


class Desk:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)
        self.lock = threading.Lock()

    def save(self, claim_number: str, title: str, body: str, asked_by: str) -> int:
        title, body = title.strip()[:200], body.strip()[:MAX_BODY]
        if not title or not body:
            raise ValueError("A draft needs a title and a body")
        with self.lock, self.db:
            cursor = self.db.execute(
                "INSERT INTO assistant_drafts (claim_number, title, body, asked_by, created_at) VALUES (?, ?, ?, ?, ?)",
                (claim_number, title, body, asked_by, datetime.now(UTC).isoformat(timespec="seconds")))
            return int(cursor.lastrowid)

    def drafts(self, claim_number: str) -> list[dict[str, Any]]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM assistant_drafts WHERE claim_number = ? ORDER BY id DESC",
                                   (claim_number,)).fetchall()
        return [dict(r) for r in rows]
