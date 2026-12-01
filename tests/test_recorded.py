import json

import pytest
from pydantic import BaseModel

from claimstack.local import LocalFolder, LogNotifier
from claimstack.ports import ClaudeCall, MissingRecording, Refused, Truncated
from claimstack.recorded import RecordedClaude


class Greeting(BaseModel):
    text: str


def call(key: str) -> ClaudeCall:
    return ClaudeCall(step="extract", key=key, system="", content=[], model="claude-opus-5-5", effort="high",
                      max_tokens=1000)


def record(root, key, body):
    path = root / f"{key}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(body), encoding="utf-8")


def test_replays_structured_and_cited_replies(tmp_path):
    record(tmp_path, "C1/extract/a.pdf#1-1", {"stop_reason": "end_turn", "output": {"text": "hello"}})
    record(tmp_path, "C1/answer/q1", {"stop_reason": "end_turn", "content": [
        {"text": "The roof ", "citations": []},
        {"text": "was hit by hail", "citations": [
            {"document_index": 0, "cited_text": "Hail.", "start_block_index": 2, "end_block_index": 3}]},
    ]})
    claude = RecordedClaude(tmp_path)
    assert claude.structured(call("C1/extract/a.pdf#1-1"), Greeting).text == "hello"
    parts = claude.cited(call("C1/answer/q1"))
    assert parts[1].citations[0].start_block_index == 2
    assert [c.key for c in claude.calls] == ["C1/extract/a.pdf#1-1", "C1/answer/q1"]


def test_refusal_cut_off_and_missing_recordings_raise(tmp_path):
    record(tmp_path, "C1/extract/r", {"stop_reason": "refusal", "stop_details": {"category": "cyber"}})
    record(tmp_path, "C1/extract/t", {"stop_reason": "max_tokens"})
    claude = RecordedClaude(tmp_path)
    with pytest.raises(Refused) as refused:
        claude.structured(call("C1/extract/r"), Greeting)
    assert refused.value.category == "cyber"
    with pytest.raises(Truncated):
        claude.structured(call("C1/extract/t"), Greeting)
    with pytest.raises(MissingRecording):
        claude.structured(call("C1/extract/nothing"), Greeting)


def test_local_folder_and_log_notifier(tmp_path):
    (tmp_path / "claims" / "CLM-1").mkdir(parents=True)
    (tmp_path / "claims" / "CLM-1" / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / "claims" / "CLM-1" / ".DS_Store").write_bytes(b"")
    source = LocalFolder(tmp_path / "claims")
    assert source.claim_numbers() == ["CLM-1"]
    assert [p.name for p in source.files("CLM-1")] == ["a.pdf"]
    notifier = LogNotifier(tmp_path / "notify.log")
    notifier.notify("CLM-1", "2 facts need a reviewer", "...")
    assert json.loads((tmp_path / "notify.log").read_text())["subject"] == "2 facts need a reviewer"
