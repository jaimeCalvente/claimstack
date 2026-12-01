"""Photo metadata read by code: when the photo was taken, from its EXIF data."""

from datetime import datetime
from pathlib import Path

from PIL import Image, UnidentifiedImageError

EXIF_IFD = 0x8769
DATE_TIME_ORIGINAL = 0x9003
DATE_TIME = 0x0132


def taken_at(path: Path) -> datetime | None:
    try:
        exif = Image.open(path).getexif()
    except (UnidentifiedImageError, OSError):
        return None
    raw = exif.get_ifd(EXIF_IFD).get(DATE_TIME_ORIGINAL) or exif.get(DATE_TIME)
    try:
        return datetime.strptime(str(raw), "%Y:%m:%d %H:%M:%S") if raw else None
    except ValueError:
        return None
