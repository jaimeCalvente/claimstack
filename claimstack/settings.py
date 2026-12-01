"""Settings, read from environment variables. Every default works offline with no API key."""

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STEPS = ("classify", "extract", "answer", "draft", "assistant")
DEFAULT_MODEL = "claude-opus-5-5"
DEFAULT_EFFORT = {"classify": "medium", "extract": "high", "answer": "medium", "draft": "high", "assistant": "medium"}
DEFAULT_MAX_TOKENS = {"classify": 16000, "extract": 64000, "answer": 16000, "draft": 64000, "assistant": 16000}


@dataclass(frozen=True)
class StepConfig:
    model: str
    effort: str
    max_tokens: int


@dataclass(frozen=True)
class Settings:
    data_dir: Path = ROOT / "data"
    # "recorded" replays fixtures/recorded; "anthropic" calls the Claude API.
    claude: str = "recorded"
    recordings: Path = ROOT / "fixtures" / "recorded"
    # Server-side refusal fallback: "default" lets the API pick, "" turns it off.
    fallbacks: str = "default"
    # "auto" uses Tesseract for scanned pages when it is installed, "off" never does.
    ocr: str = "auto"
    reference_dir: Path | None = None
    samples_dir: Path = ROOT / "samples" / "claims"
    # "1" loads the sample claims into an empty database; "demo" also takes the demo claim part of the
    # way through review, so every page of the reviewer UI has something to show.
    seed: str = ""
    reviewer: str = ""  # the reviewer's name shown in the UI until sign-in exists
    steps: dict[str, StepConfig] = field(default_factory=dict)

    def step(self, name: str) -> StepConfig:
        return self.steps.get(name) or StepConfig(DEFAULT_MODEL, DEFAULT_EFFORT[name], DEFAULT_MAX_TOKENS[name])

    @property
    def db_path(self) -> Path:
        return self.data_dir / "claimstack.db"


def from_env(env: dict[str, str] | None = None) -> Settings:
    env = dict(os.environ if env is None else env)
    model = env.get("CLAIMSTACK_MODEL") or DEFAULT_MODEL
    steps = {}
    for name in STEPS:
        upper = name.upper()
        steps[name] = StepConfig(
            model=env.get(f"CLAIMSTACK_MODEL_{upper}") or model,
            effort=env.get(f"CLAIMSTACK_EFFORT_{upper}") or DEFAULT_EFFORT[name],
            max_tokens=int(env.get(f"CLAIMSTACK_MAX_TOKENS_{upper}") or DEFAULT_MAX_TOKENS[name]),
        )
    reference = env.get("CLAIMSTACK_REFERENCE_DIR")
    claude = env.get("CLAIMSTACK_CLAUDE") or "recorded"
    if claude not in ("recorded", "anthropic"):
        raise ValueError(f"CLAIMSTACK_CLAUDE must be 'recorded' or 'anthropic', not {claude!r}")
    return Settings(
        data_dir=Path(env.get("CLAIMSTACK_DATA_DIR") or ROOT / "data"),
        claude=claude,
        recordings=Path(env.get("CLAIMSTACK_RECORDINGS") or ROOT / "fixtures" / "recorded"),
        fallbacks=env.get("CLAIMSTACK_FALLBACKS", "default"),
        ocr=env.get("CLAIMSTACK_OCR") or "auto",
        reference_dir=Path(reference) if reference else None,
        samples_dir=Path(env.get("CLAIMSTACK_SAMPLES_DIR") or ROOT / "samples" / "claims"),
        seed=env.get("CLAIMSTACK_SEED") or "",
        reviewer=env.get("CLAIMSTACK_REVIEWER") or "",
        steps=steps,
    )
