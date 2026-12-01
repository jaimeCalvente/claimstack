"""Wraps the real client and saves every reply in the format RecordedClaude replays."""

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from claimstack.claude import AnthropicClaude
from claimstack.ports import CitedPart, ClaudeCall, Refused
from claimstack.recorded import recording_path


class RecordingClaude:
    def __init__(self, inner: AnthropicClaude, root: Path):
        self.inner = inner
        self.root = root
        self.usage: list[dict[str, Any]] = []

    def _save(self, call: ClaudeCall, body: dict[str, Any]) -> None:
        last = self.inner.last
        self.usage.append({"key": call.key, **last.get("usage", {})})
        path = recording_path(self.root, call.key)
        path.parent.mkdir(parents=True, exist_ok=True)
        recording = {"key": call.key, "step": call.step, "requested_model": call.model, "effort": call.effort,
                     "model": last.get("model"), "source": f"recorded {datetime.now(UTC):%Y-%m-%d}",
                     "request": call.meta, "stop_reason": last.get("stop_reason"), "usage": last.get("usage"),
                     **body}
        path.write_text(json.dumps(recording, indent=2) + "\n", encoding="utf-8", newline="\n")

    def structured[T: BaseModel](self, call: ClaudeCall, schema: type[T]) -> T:
        try:
            result = self.inner.structured(call, schema)
        except Refused as e:
            self._save(call, {"stop_details": {"category": e.category}})
            raise
        self._save(call, {"output": result.model_dump(mode="json")})
        return result

    def cited(self, call: ClaudeCall) -> list[CitedPart]:
        try:
            parts = self.inner.cited(call)
        except Refused as e:
            self._save(call, {"stop_details": {"category": e.category}})
            raise
        self._save(call, {"content": [p.model_dump(mode="json") for p in parts]})
        return parts
