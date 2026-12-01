"""The document pipeline end to end: intake, extraction, checks, reconciliation and status."""

from dataclasses import dataclass
from pathlib import Path

from claimstack.extract import extract_all
from claimstack.intake import read_claim
from claimstack.models import ClaimFile
from claimstack.ocr import make_ocr
from claimstack.ports import Claude, Ocr
from claimstack.reconcile import Reconciliation, reconcile
from claimstack.recorded import RecordedClaude
from claimstack.settings import Settings
from claimstack.verify import verify_claim


@dataclass
class Services:
    settings: Settings
    claude: Claude
    ocr: Ocr | None = None


def make_claude(settings: Settings) -> Claude:
    if settings.claude == "anthropic":
        from claimstack.claude import AnthropicClaude  # imported only when a real run is asked for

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
