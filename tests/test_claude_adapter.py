"""The real adapter, driven by a stand-in for the SDK client: no network, no key."""

from types import SimpleNamespace

import anthropic
import httpx2
import pytest
from pydantic import BaseModel

from claimstack.claude import FALLBACK_BETA, AnthropicClaude
from claimstack.ports import ClaudeCall, ClaudeError, Refused, Truncated


class Greeting(BaseModel):
    text: str


class FakeStream:
    def __init__(self, message):
        self.message = message

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeSdk:
    def __init__(self, message=None, error=None):
        self.kwargs = None
        self.message, self.error = message, error
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self.stream))

    def stream(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        return FakeStream(self.message)


def message(stop_reason="end_turn", parsed=None, content=(), category=None):
    return SimpleNamespace(
        model="claude-opus-5-5", stop_reason=stop_reason, parsed_output=parsed, content=list(content),
        stop_details=SimpleNamespace(category=category) if category else None,
        usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
    )


CALL = ClaudeCall(step="extract", key="C1/extract/a.pdf#1-1", system="sys", content=[{"type": "text", "text": "x"}],
                  model="claude-opus-5-5", effort="high", max_tokens=64000)


def test_structured_call_sends_effort_fallbacks_and_schema():
    sdk = FakeSdk(message(parsed=Greeting(text="hi")))
    claude = AnthropicClaude(client=sdk)
    assert claude.structured(CALL, Greeting).text == "hi"
    assert sdk.kwargs["output_format"] is Greeting
    assert sdk.kwargs["output_config"] == {"effort": "high"}
    assert sdk.kwargs["thinking"] == {"type": "adaptive"}
    assert sdk.kwargs["betas"] == [FALLBACK_BETA] and sdk.kwargs["fallbacks"] == "default"
    assert claude.last["usage"] == {"input_tokens": 1200, "output_tokens": 300}


def test_fallbacks_can_be_turned_off():
    sdk = FakeSdk(message(parsed=Greeting(text="hi")))
    AnthropicClaude(fallbacks="", client=sdk).structured(CALL, Greeting)
    assert "fallbacks" not in sdk.kwargs and "betas" not in sdk.kwargs


def test_refusal_and_cut_off_are_raised_not_parsed():
    with pytest.raises(Refused) as refused:
        AnthropicClaude(client=FakeSdk(message("refusal", category="general_harms"))).structured(CALL, Greeting)
    assert refused.value.category == "general_harms"
    with pytest.raises(Truncated):
        AnthropicClaude(client=FakeSdk(message("max_tokens"))).structured(CALL, Greeting)


def test_cited_reply_keeps_text_parts_and_block_citations():
    cite = SimpleNamespace(type="content_block_location", document_index=1, document_title="a.pdf, page 1",
                           cited_text="Hail.", start_block_index=4,
                           end_block_index=5)
    blocks = [SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text="Cause: ", citations=None),
              SimpleNamespace(type="text", text="hail", citations=[cite])]
    parts = AnthropicClaude(client=FakeSdk(message(content=blocks))).cited(CALL)
    assert [p.text for p in parts] == ["Cause: ", "hail"]
    assert parts[1].citations[0].start_block_index == 4


def test_connection_errors_become_claude_errors():
    error = anthropic.APIConnectionError(request=httpx2.Request("POST", "https://api.anthropic.com/v1/messages"))
    with pytest.raises(ClaudeError, match="could not reach"):
        AnthropicClaude(client=FakeSdk(error=error)).structured(CALL, Greeting)
