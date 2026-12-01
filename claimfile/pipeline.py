"""The document pipeline end to end: intake, extraction, checks, reconciliation and status."""

from dataclasses import dataclass
from pathlib import Path

from claimfile.extract import extract_all
from claimfile.intake import read_claim
from claimfile.models import ClaimFile
from claimfile.ocr import make_ocr
from claimfile.ports import Claude, Ocr
from claimfile.reconcile import Reconciliation, reconcile
from claimfile.recorded import RecordedClaude
from claimfile.settings import Settings
from claimfile.verify import verify_claim


@dataclass
class Services:
    settings: Settings
    claude: Claude
    ocr: Ocr | None = None


def make_claude(settings: Settings) -> Claude:
    if settings.claude == "anthropic":
        from claimfile.claude import AnthropicClaude  # imported only when a real run is asked for

        return AnthropicClaude(fallbacks=settings.fallbacks)
    return RecordedClaude(settings.recordings)


def make_services(settings: Settings) -> Services:
    return Services(settings=settings, claude=make_claude(settings), ocr=make_ocr(settings))


def process_claim(services: Services, claim_number: str, paths: list[Path]) -> ClaimFile:
    folders = {p.parent for p in paths}
    if len(folders) != 1:
        raise ValueError("All files of a claim must be in one folder")
    folder = folders.pop()
    claim = read_claim(services.claude, services.settings, claim_number, paths)
    extract_all(services.claude, services.settings, claim, folder)
    verify_claim(claim, services.ocr, folder)
    return claim


def status(claim: ClaimFile, result: Reconciliation) -> str:
    """Where the claim is before drafting (the later states come from the package sections)."""
    if not claim.documents:
        return "collecting"
    if claim.needs_review():
        return "needs_review"
    if result.blocks:
        return "blocked"
    return "reconciled"


def run(services: Services, claim_number: str, paths: list[Path]) -> tuple[ClaimFile, Reconciliation, str]:
    claim = process_claim(services, claim_number, paths)
    result = reconcile(claim)
    return claim, result, status(claim, result)
