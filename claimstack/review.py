"""What a reviewer can do to a fact in the queue: confirm it, correct it, or reject it."""

from claimstack.models import Check, ClaimFile, Fact


class ReviewError(ValueError):
    pass


def _replace(claim: ClaimFile, fact_id: str, **changes) -> Fact:
    for index, f in enumerate(claim.facts):
        if f.id == fact_id:
            claim.facts[index] = f.model_copy(update=changes)
            return claim.facts[index]
    raise ReviewError(f"No fact {fact_id} in claim {claim.claim_number}")


def confirm(claim: ClaimFile, fact_id: str, reviewer: str) -> Fact:
    return _replace(claim, fact_id, check=Check.CONFIRMED, method="reviewer",
                    note=f"Confirmed by {reviewer} against the page")


def correct(claim: ClaimFile, fact_id: str, reviewer: str, value: str, quote: str | None = None) -> Fact:
    old = next((f for f in claim.facts if f.id == fact_id), None)
    if old is None:
        raise ReviewError(f"No fact {fact_id} in claim {claim.claim_number}")
    if not value.strip():
        raise ReviewError("A corrected value cannot be empty")
    return _replace(claim, fact_id, value=value, quote=quote if quote is not None else old.quote,
                    check=Check.CORRECTED, method="reviewer", note=f"Corrected by {reviewer}; was {old.value!r}")


def reject(claim: ClaimFile, fact_id: str, reviewer: str, reason: str) -> Fact:
    return _replace(claim, fact_id, check=Check.REJECTED, method="reviewer", note=f"Rejected by {reviewer}: {reason}")
