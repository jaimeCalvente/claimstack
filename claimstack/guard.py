"""The drafting guard. A drafted sentence reaches a reviewer only if:

- every placeholder it uses exists in the claim file,
- every number written outside a placeholder is a number found in the claim file,
- every factual sentence cites a document page that exists (or the package's own tables), and
- a sentence using a placeholder cites a page that placeholder's value comes from.
"""

import re
from decimal import Decimal

from claimstack.models import TRUSTED, ClaimFile
from claimstack.placeholders import PSEUDO_SOURCES, Placeholder, Ref
from claimstack.text import numbers_in

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")


def placeholders_in(text: str) -> list[str]:
    return PLACEHOLDER.findall(text)


def fill(text: str, values: dict[str, Placeholder]) -> str:
    return PLACEHOLDER.sub(lambda m: values[m.group(1)].value if m.group(1) in values else m.group(0), text)


def claim_numbers(claim: ClaimFile, values: dict[str, Placeholder]) -> set[Decimal]:
    """Every number that appears in a checked fact's value, or in a placeholder's value."""
    numbers: set[Decimal] = set()
    for f in claim.facts:
        if f.check in TRUSTED:
            numbers |= numbers_in(f.value)
    for p in values.values():
        numbers |= numbers_in(p.value)
    return numbers


def ref_exists(claim: ClaimFile, ref: Ref) -> bool:
    if ref.document_id in PSEUDO_SOURCES:
        return True
    doc = next((d for d in claim.documents if d.id == ref.document_id), None)
    return doc is not None and ref.page in doc.pages


def check_sentence(text: str, factual: bool, sources: list[Ref], claim: ClaimFile,
                   values: dict[str, Placeholder], known_numbers: set[Decimal]) -> list[str]:
    problems = []
    used = placeholders_in(text)
    for name in used:
        if name not in values:
            problems.append(f"uses {{{{{name}}}}}, which the claim file does not have")
    outside = PLACEHOLDER.sub(" ", text)
    for number in sorted(numbers_in(outside) - known_numbers):
        problems.append(f"contains the figure {number}, which is not in the claim file")
    bad = [r for r in sources if not ref_exists(claim, r)]
    for ref in bad:
        problems.append(f"cites page {ref.page} of {ref.document_id}, which does not exist")
    if factual and not sources:
        problems.append("states a fact without citing a page")
    if not factual and (used or numbers_in(outside)):
        problems.append("is marked as not factual but contains a figure or placeholder")
    cited = {(r.document_id, r.page) for r in sources} | {(r.document_id, 0) for r in sources}
    for name in used:
        if name in values and not any((s.document_id, s.page) in cited for s in values[name].sources):
            problems.append(f"uses {{{{{name}}}}} without citing where it comes from")
    return problems


def unsupported_figures(final_text: str, known_numbers: set[Decimal]) -> set[Decimal]:
    """Numbers in finished text that are not in the claim file. The evaluation counts these."""
    return numbers_in(final_text) - known_numbers
