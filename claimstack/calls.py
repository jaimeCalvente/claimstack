"""Building the content of a Claude call: PDF document blocks, image blocks and text."""

import base64
from typing import Any

from claimstack.ports import ClaudeCall
from claimstack.settings import Settings


def _b64(data: bytes) -> str:
    return base64.standard_b64encode(data).decode("ascii")


def pdf_block(data: bytes, title: str | None = None) -> dict[str, Any]:
    block: dict[str, Any] = {"type": "document",
                             "source": {"type": "base64", "media_type": "application/pdf", "data": _b64(data)}}
    if title:
        block["title"] = title
    return block


def image_block(data: bytes, media_type: str) -> dict[str, Any]:
    return {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": _b64(data)}}


def text_block(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def call_for(settings: Settings, step: str, key: str, system: str, content: list[dict[str, Any]],
             **meta: Any) -> ClaudeCall:
    config = settings.step(step)
    return ClaudeCall(step=step, key=key, system=system, content=content, model=config.model, effort=config.effort,
                      max_tokens=config.max_tokens, meta=meta)
