"""Where a fact's quote sits on its page, for highlighting it over the page image.

PDFium searches the page's text layer and returns rectangles in PDF points; they are turned into
percentages of the page so the browser can place them over an image of any size. Scanned pages
have no text layer and so no highlights.
"""

from pathlib import Path

import pypdfium2

from claimstack.models import Fact
from claimstack.pdftext import PDFIUM_LOCK

Box = dict[str, float]


def _search(textpage, page_size: tuple[float, float], text: str) -> list[Box]:
    width, height = page_size
    searcher = textpage.search(text, match_case=False)
    found = searcher.get_next()
    if not found:
        return []
    index, count = found
    boxes = []
    for i in range(textpage.count_rects(index, count)):
        left, bottom, right, top = textpage.get_rect(i)
        boxes.append({"x": round(100 * left / width, 3), "y": round(100 * (height - top) / height, 3),
                      "w": round(100 * (right - left) / width, 3), "h": round(100 * (top - bottom) / height, 3)})
    return boxes


def find(textpage, page_size: tuple[float, float], quote: str) -> list[Box]:
    """The quote's boxes. A quote that runs over a line break is found by its first and last words."""
    quote = " ".join(quote.split())
    boxes = _search(textpage, page_size, quote)
    words = quote.split()
    if not boxes and len(words) > 8:
        boxes = _search(textpage, page_size, " ".join(words[:6])) + _search(textpage, page_size, " ".join(words[-6:]))
    return boxes


def highlights(pdf: Path, facts: list[Fact]) -> dict[str, dict]:
    """fact id -> {"page": n, "boxes": [...]}, for facts whose quote is on a page of this PDF."""
    with PDFIUM_LOCK:
        return _highlights(pdf, facts)


def _highlights(pdf: Path, facts: list[Fact]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    found: dict[tuple[int, str], list[Box]] = {}
    document = pypdfium2.PdfDocument(pdf)
    try:
        for fact in facts:
            if not fact.quote or not 1 <= fact.page <= len(document):
                continue
            key = (fact.page, fact.quote)
            if key not in found:
                page = document[fact.page - 1]
                textpage = page.get_textpage()
                found[key] = find(textpage, page.get_size(), fact.quote)
                textpage.close()
                page.close()
            if found[key]:
                out[fact.id] = {"page": fact.page, "boxes": found[key]}
    finally:
        document.close()
    return out
