"""The real Claude client, on the Anthropic Python SDK.

Every call streams (PDFs make long inputs, extractions make long outputs), sets the effort
explicitly, and opts into server-side refusal fallbacks. Structured replies use output_format
(structured outputs); cited replies use citations instead, because the two cannot be combined.
"""

from typing import Any

import anthropic
from pydantic import BaseModel

from claimstack.ports import Citation, CitedPart, ClaudeCall, ClaudeError, Refused, Truncated

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class AnthropicClaude:
    def __init__(self, fallbacks: str = "default", client: anthropic.Anthropic | None = None):
        # Credentials come from ANTHROPIC_API_KEY or an `ant auth login` profile.
        self.client = client or anthropic.Anthropic()
        self.fallbacks = fallbacks
        self.last: dict[str, Any] = {}  # model, stop reason and usage of the latest call, for recordings

    def _stream(self, call: ClaudeCall, **extra: Any):
        options: dict[str, Any] = {}
        if self.fallbacks:
            options = {"betas": [FALLBACK_BETA], "fallbacks": self.fallbacks}
        try:
            with self.client.beta.messages.stream(
                model=call.model,
                max_tokens=call.max_tokens,
                system=call.system,
                messages=[{"role": "user", "content": call.content}],
                thinking={"type": "adaptive"},
                output_config={"effort": call.effort},
                **options,
                **extra,
            ) as stream:
                message = stream.get_final_message()
        except anthropic.BadRequestError as e:
            raise ClaudeError(f"{call.key}: the request was rejected: {e.message}") from e
        except anthropic.AuthenticationError as e:
            raise ClaudeError("No valid Claude credentials: set ANTHROPIC_API_KEY or run `ant auth login`") from e
        except anthropic.PermissionDeniedError as e:
            raise ClaudeError(f"{call.key}: this key may not use {call.model}") from e
        except anthropic.NotFoundError as e:
            raise ClaudeError(f"{call.key}: model {call.model} was not found") from e
        except anthropic.RateLimitError as e:
            raise ClaudeError(f"{call.key}: rate limited after retries; try again later") from e
        except anthropic.APIStatusError as e:
            raise ClaudeError(f"{call.key}: the API returned {e.status_code}; try again later") from e
        except anthropic.APIConnectionError as e:
            raise ClaudeError(f"{call.key}: could not reach the Claude API") from e

        usage = message.usage
        self.last = {
            "model": message.model,  # the fallback model, if one served the reply
            "stop_reason": message.stop_reason,
            "usage": {"input_tokens": usage.input_tokens, "output_tokens": usage.output_tokens},
            "request_id": getattr(message, "_request_id", None),
        }
        if message.stop_reason == "refusal":
            category = message.stop_details.category if message.stop_details else None
            raise Refused(call.key, category)
        if message.stop_reason == "max_tokens":
            raise Truncated(f"{call.key}: the reply was cut off at {call.max_tokens} tokens")
        return message

    def structured[T: BaseModel](self, call: ClaudeCall, schema: type[T]) -> T:
        message = self._stream(call, output_format=schema)
        if message.parsed_output is None:
            raise ClaudeError(f"{call.key}: the reply did not match the expected structure")
        return message.parsed_output

    def cited(self, call: ClaudeCall) -> list[CitedPart]:
        message = self._stream(call)
        parts = []
        for block in message.content:
            if block.type != "text":
                continue  # thinking and fallback blocks carry no answer text
            citations = [
                Citation(document_index=c.document_index, document_title=c.document_title, cited_text=c.cited_text,
                         start_block_index=c.start_block_index, end_block_index=c.end_block_index)
                for c in block.citations or []
                if c.type == "content_block_location"
            ]
            parts.append(CitedPart(text=block.text, citations=citations))
        return parts
