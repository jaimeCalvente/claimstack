import json
from pathlib import Path

import pytest

from claimstack.local import LocalFolder
from claimstack.recorded import RecordedClaude
from claimstack.settings import ROOT, from_env

WHITAKER, CASTILLO, BENTON = "CLM-26-0871", "CLM-26-0944", "CLM-26-1012"
SAMPLES = LocalFolder(ROOT / "samples" / "claims")


@pytest.fixture
def settings(tmp_path):
    return from_env({"CLAIMSTACK_DATA_DIR": str(tmp_path / "data"), "CLAIMSTACK_OCR": "off"})


@pytest.fixture
def claude(settings):
    return RecordedClaude(settings.recordings)


def sample_paths(claim_number: str) -> list[Path]:
    return SAMPLES.files(claim_number)


def expected(claim_number: str) -> dict:
    return json.loads((ROOT / "evaluation" / "expected" / f"{claim_number}.json").read_text(encoding="utf-8"))
