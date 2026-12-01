"""Optional local OCR for scanned pages, used only to confirm quotes. Tesseract must be installed
separately; without it, quotes on scans are left for a reviewer."""

import shutil
import subprocess
import tempfile
from pathlib import Path

import pypdfium2

from claimstack.pdftext import PDFIUM_LOCK
from claimstack.ports import Ocr
from claimstack.settings import Settings


class TesseractOcr:
    name = "tesseract"

    def __init__(self, binary: str):
        self.binary = binary

    def read_page(self, pdf: Path, page: int) -> str | None:
        with PDFIUM_LOCK:
            document = pypdfium2.PdfDocument(pdf)
            try:
                image = document[page - 1].render(scale=300 / 72).to_pil()
            finally:
                document.close()
        with tempfile.TemporaryDirectory() as folder:
            png = Path(folder) / "page.png"
            image.save(png)
            result = subprocess.run([self.binary, str(png), "stdout"], capture_output=True, text=True, timeout=120,
                                    check=False)
        return result.stdout if result.returncode == 0 else None


def make_ocr(settings: Settings) -> Ocr | None:
    if settings.ocr == "off":
        return None
    binary = shutil.which("tesseract")
    return TesseractOcr(binary) if binary else None
