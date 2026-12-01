"""The outside world as small interfaces. The pipeline only talks to these, so tests and the demo
can use local or recorded implementations, and the real ones can be swapped in by settings."""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel


@dataclass(frozen=True)
class ClaudeCall:
    step: str  # classify, extract, answer or draft
    key: str  # names the recording, e.g. "CLM-26-0871/extract/WHITAKER_J_HAIL.pdf#1-4"
    system: str
    content: list[dict[str, Any]]  # the user turn: document, image and text blocks
    model: str
    effort: str
    max_tokens: int
    meta: dict[str, Any] = field(default_factory=dict)  # not sent; kept with a recording


class Citation(BaseModel):
    document_index: int
    document_title: str | None = None
    cited_text: str
    start_block_index: int
    end_block_index: int


class CitedPart(BaseModel):
    """A run of answer text and the source blocks Claude cited for it (none for linking words)."""

    text: str
    citations: list[Citation] = []


class ClaudeError(Exception):
    """Claude gave no usable answer. The message says why, in words a reviewer can act on."""


class Refused(ClaudeError):
    def __init__(self, key: str, category: str | None):
        super().__init__(f"Claude declined {key} (category: {category or 'none given'})")
        self.category = category


class Truncated(ClaudeError):
    pass


class MissingRecording(ClaudeError):
    pass


class Claude(Protocol):
    def structured[T: BaseModel](self, call: ClaudeCall, schema: type[T]) -> T:
        """A reply that validates against schema (structured outputs)."""
        ...

    def cited(self, call: ClaudeCall) -> list[CitedPart]:
        """A text reply whose parts cite the documents in the call (citations)."""
        ...


class Ocr(Protocol):
    name: str

    def read_page(self, pdf: Path, page: int) -> str | None:
        """Text recognised on a rendered page, or None when it cannot be read."""
        ...


class ClaimSource(Protocol):
    """Where claim folders come from: a local folder now, a Drive folder later."""

    def claim_numbers(self) -> list[str]: ...

    def files(self, claim_number: str) -> list[Path]: ...


class Notifier(Protocol):
    def notify(self, claim_number: str, subject: str, body: str) -> None: ...
