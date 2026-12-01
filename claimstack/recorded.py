"""A Claude client that replays recorded responses, so tests, CI and the demo need no API key.

Each call's key names a JSON file under the recordings folder:

    fixtures/recorded/CLM-26-0871/extract/WHITAKER_J_HAIL.pdf#1-4.json

A recording holds what the API returned: "output" for a structured reply, "content" for a cited
reply, and the stop reason, so refusals and cut-off replies can be replayed too.
"""

import json
from pathlib import Path

from pydantic import BaseModel

from claimstack.ports import Citation, CitedPart, ClaudeCall, MissingRecording, Refused, Truncated


def recording_path(root: Path, key: str) -> Path:
    return root / f"{key}.json"


class RecordedClaude:
    def __init__(self, root: Path):
        self.root = root
        self.calls: list[ClaudeCall] = []

    def _load(self, call: ClaudeCall) -> dict:
        self.calls.append(call)
        path = recording_path(self.root, call.key)
        if not path.exists():
            raise MissingRecording(f"No recorded response for {call.key}. Offline, only the sample claims can be "
                                   "read; set CLAIMSTACK_CLAUDE=anthropic to read new documents.")
        recording = json.loads(path.read_text(encoding="utf-8"))
        if recording.get("stop_reason") == "refusal":
            raise Refused(call.key, (recording.get("stop_details") or {}).get("category"))
        if recording.get("stop_reason") == "max_tokens":
            raise Truncated(f"The reply for {call.key} was cut off at max_tokens")
        return recording

    def structured[T: BaseModel](self, call: ClaudeCall, schema: type[T]) -> T:
        return schema.model_validate(self._load(call)["output"])

    def cited(self, call: ClaudeCall) -> list[CitedPart]:
        parts = [CitedPart.model_validate(part) for part in self._load(call)["content"]]
        documents = [block for block in call.content if block.get("type") == "document"]
        for part in parts:
            part.citations = [repoint(c, documents) for c in part.citations]
        return parts


def _lines(document: dict) -> list[str]:
    return [block["text"] for block in document["source"]["content"]]


def repoint(citation: Citation, documents: list[dict]) -> Citation:
    """Search ranking depends on everything else in the index, so the passages of a replayed call can
    come in another order than when it was recorded. Point the citation at the passage with the same
    title that holds the cited text, as the real API would have done for this request."""
    def holds(index: int) -> int | None:
        lines = _lines(documents[index])
        return next((i for i, line in enumerate(lines) if line == citation.cited_text), None)

    if 0 <= citation.document_index < len(documents):
        lines = _lines(documents[citation.document_index])
        if "".join(lines[citation.start_block_index:citation.end_block_index]) == citation.cited_text:
            return citation
    for index, document in enumerate(documents):
        if document.get("title") == citation.document_title and (line := holds(index)) is not None:
            return citation.model_copy(update={"document_index": index, "start_block_index": line,
                                               "end_block_index": line + 1})
    return citation
