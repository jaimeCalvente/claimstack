"""Small reportlab helpers shared by the sample document generators."""

from pathlib import Path

from reportlab.lib.pagesizes import letter
from reportlab.pdfgen.canvas import Canvas

WIDTH, HEIGHT = letter
MARGIN = 42


def new_canvas(path: Path, title: str) -> Canvas:
    # invariant=1 leaves out the creation date and random ID, so the bytes are the same on every run.
    canvas = Canvas(str(path), pagesize=letter, invariant=1)
    canvas.setTitle(title)
    canvas.setAuthor("Claimstack sample generator (fictional data)")
    return canvas


def text_lines(canvas: Canvas, x: float, y: float, lines: list[str], size: float = 10, leading: float = 14,
               font: str = "Helvetica") -> float:
    """Draw lines top-down and return the y below the last one."""
    canvas.setFont(font, size)
    for line in lines:
        canvas.drawString(x, y, line)
        y -= leading
    return y


def wrap(text: str, width: int) -> list[str]:
    words, lines, current = text.split(), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > width:
            lines.append(current)
            current = word
        else:
            current = f"{current} {word}".strip()
    if current:
        lines.append(current)
    return lines


def footer(canvas: Canvas, left: str, page: int, pages: int) -> None:
    canvas.setFont("Helvetica", 7.5)
    canvas.drawString(MARGIN, 26, left)
    canvas.drawRightString(WIDTH - MARGIN, 26, f"Page {page} of {pages}")
