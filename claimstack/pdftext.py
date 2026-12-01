"""Read each file in a claim folder into pages of text. The text layer is what quotes are checked
against later; a page without one (a scan or a photo) can only be read by looking at it."""

import hashlib
import threading
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader, PdfWriter

from claimstack.models import Page, SourceFile

MEDIA_TYPES = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
               ".csv": "text/csv", ".txt": "text/plain"}
# Fewer characters than this on a page means there is no usable text layer.
MIN_TEXT = 20
# PDFium (pypdfium2) is not thread-safe, and the API renders pages from several worker threads.
PDFIUM_LOCK = threading.Lock()


def media_type(path: Path) -> str:
    return MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")


def read_file(path: Path) -> SourceFile:
    data = path.read_bytes()
    kind = media_type(path)
    if kind == "application/pdf":
        pages = [
            Page(number=n, text=text, has_text_layer=len(text.strip()) >= MIN_TEXT)
            for n, text in enumerate((page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages), start=1)
        ]
    elif kind in ("text/csv", "text/plain"):
        pages = [Page(number=1, text=data.decode("utf-8-sig"), has_text_layer=True)]
    else:
        pages = [Page(number=1)]
    return SourceFile(name=path.name, sha256=hashlib.sha256(data).hexdigest(), media_type=kind, pages=pages)


def pdf_pages(path: Path, first: int, last: int) -> bytes:
    """A new PDF with only pages first..last (1-based), so Claude reads just one logical document."""
    reader = PdfReader(path)
    writer = PdfWriter()
    for index in range(first - 1, last):
        writer.add_page(reader.pages[index])
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
