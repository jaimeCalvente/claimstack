"""Damage photos drawn with Pillow, so they carry no licence questions. Each gets an EXIF date
taken, like a phone photo would. Grain, light falloff and perspective make them read as photos of
a roof, a gutter or siding at thumbnail size, rather than as diagrams."""

import random
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from samplegen.claims import Photo

SIZE = (1200, 900)
EXIF_IFD = 0x8769
DATE_TIME_ORIGINAL = 0x9003


def textured(size, colour, rng: random.Random, amount: float = 0.35, sigma: int = 45) -> Image.Image:
    """A flat colour with photographic grain laid over it."""
    flat = Image.new("RGB", size, colour)
    noise = Image.effect_noise(size, sigma).filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 0.9))).convert("RGB")
    return Image.blend(flat, ImageChops.overlay(flat, noise), amount)


def light(image: Image.Image, top: float, bottom: float, left: float = 1.0, right: float = 1.0) -> Image.Image:
    """Brighten or darken smoothly across the frame, like daylight falling on a surface."""
    w, h = image.size
    corners = Image.new("L", (2, 2))
    corners.putdata([min(255, int(200 * top * left)), min(255, int(200 * top * right)),
                     min(255, int(200 * bottom * left)), min(255, int(200 * bottom * right))])
    gain = corners.resize((w, h), Image.Resampling.BILINEAR)
    lifted = Image.eval(image, lambda v: min(255, int(v * 1.27)))  # 200 * 1.27 is about 255
    return ImageChops.multiply(lifted, gain.convert("RGB"))


def vignette(image: Image.Image, strength: float = 0.35) -> Image.Image:
    w, h = image.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).ellipse((-w * 0.2, -h * 0.25, w * 1.2, h * 1.25), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(w // 7))
    dark = Image.blend(image, Image.new("RGB", (w, h), (18, 18, 20)), strength)
    return Image.composite(image, dark, mask)


def _solve(rows: list[list[float]]) -> list[float]:
    """Gaussian elimination for the 8x8 perspective system (no numpy needed)."""
    n = len(rows)
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(rows[r][col]))
        rows[col], rows[pivot] = rows[pivot], rows[col]
        for r in range(n):
            if r != col:
                factor = rows[r][col] / rows[col][col]
                rows[r] = [a - factor * b for a, b in zip(rows[r], rows[col], strict=True)]
    return [rows[i][n] / rows[i][i] for i in range(n)]


def recede(image: Image.Image, squeeze: float = 0.2) -> Image.Image:
    """Perspective: the far (top) edge looks narrower, as when photographing a roof slope."""
    w, h = image.size
    inset = w * squeeze
    rows = []
    for (x, y), (u, v) in zip([(0, 0), (w, 0), (w, h), (0, h)], [(0, 0), (w, 0), (w - inset, h), (inset, h)],
                              strict=True):
        rows.append([x, y, 1, 0, 0, 0, -u * x, -u * y, u])
        rows.append([0, 0, 0, x, y, 1, -v * x, -v * y, v])
    return image.transform((w, h), Image.Transform.PERSPECTIVE, _solve(rows), Image.Resampling.BICUBIC)


def shingles(rng: random.Random, size, tab=150, course=64, base=(92, 90, 88), three_tab=False) -> Image.Image:
    w, h = size
    image = textured(size, base, rng, 0.6, 70)
    draw = ImageDraw.Draw(image)
    for row, y in enumerate(range(0, h, course)):
        x = -((row % 2) * tab // 2) - rng.randrange(0, 30)
        while x < w:
            width = tab if three_tab else rng.randrange(tab - 45, tab + 55)
            shade = rng.randrange(-12, 12)
            tone = tuple(max(0, c + shade) for c in base)
            draw.rectangle((x + 3, y + 3, x + width - 2, y + course - 9), fill=tone)
            draw.line((x, y, x, y + course - 6), fill=(36, 35, 34), width=3)
            x += width
        draw.rectangle((0, y + course - 8, w, y + course), fill=(44, 43, 42))  # shadow under each course
    return Image.blend(image, textured(size, base, rng, 0.9, 80), 0.45)


def hail_marks(image: Image.Image, rng: random.Random, box, count: int) -> None:
    draw = ImageDraw.Draw(image)
    x0, y0, x1, y1 = box
    for _ in range(count):
        x, y, r = rng.randrange(x0, x1), rng.randrange(y0, y1), rng.randrange(10, 17)
        draw.ellipse((x - r - 4, y - r - 4, x + r + 4, y + r + 4), fill=(124, 121, 115))  # bruise
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(30, 29, 31))  # granules knocked off
        draw.arc((x - r, y - r, x + r, y + r), 200, 320, fill=(150, 148, 140), width=2)


def scene_shingles(rng: random.Random) -> Image.Image:
    image = shingles(rng, SIZE)
    hail_marks(image, rng, (330, 250, 870, 760), 12)
    draw = ImageDraw.Draw(image)
    draw.rectangle((300, 210, 910, 790), outline=(232, 230, 218), width=7)  # chalked test square
    image = recede(image, 0.16)
    image = light(image, 0.82, 1.12, 0.92, 1.08)
    return vignette(image.filter(ImageFilter.GaussianBlur(0.8)), 0.4)


def scene_gutter(rng: random.Random) -> Image.Image:
    w, h = SIZE
    image = light(Image.new("RGB", SIZE, (160, 188, 216)), 1.08, 0.92, 1.0, 1.05)  # sky
    roof = shingles(rng, (w, 320), tab=120, course=50, base=(82, 80, 78))
    image.paste(light(roof, 0.7, 1.0), (0, 0))
    image.paste(textured((w, 80), (224, 216, 200), rng, 0.3), (0, 320))  # fascia board
    gutter = Image.new("RGB", (w, 220))
    gdraw = ImageDraw.Draw(gutter)
    for y in range(220):  # rounded aluminium: bright lip, darker belly
        t = y / 220
        v = int(250 - 60 * t) if t < 0.25 else int(235 - 120 * (t - 0.25))
        gdraw.line((0, y, w, y), fill=(v, v, min(255, v + 5)))
    gutter = Image.blend(gutter, textured((w, 220), (150, 150, 152), rng, 0.8, 30), 0.12)
    for _ in range(11):
        x, y = rng.randrange(60, w - 60), rng.randrange(70, 180)
        rx, ry = rng.randrange(26, 44), rng.randrange(13, 22)
        dent = Image.new("L", (rx * 4, ry * 4), 0)
        ImageDraw.Draw(dent).ellipse((rx, ry, rx * 3, ry * 3), fill=170)
        gutter.paste((96, 98, 104), (x - rx * 2, y - ry * 2), dent.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(gutter).arc((x - rx, y - ry + 3, x + rx, y + ry + 3), 200, 330, fill=(252, 252, 252), width=3)
    image.paste(gutter, (0, 400))
    wall = textured((w, h - 620), (196, 184, 160), rng, 0.4, 30)
    for y in range(0, h - 620, 56):
        ImageDraw.Draw(wall).rectangle((0, y, w, y + 9), fill=(140, 128, 106))
    image.paste(light(wall, 0.7, 1.0), (0, 620))
    image = light(image, 1.0, 0.86, 1.06, 0.9)
    return vignette(image.filter(ImageFilter.GaussianBlur(0.7)), 0.32)


def scene_siding(rng: random.Random) -> Image.Image:
    w, h = SIZE
    image = textured(SIZE, (200, 188, 164), rng, 0.45, 35)
    draw = ImageDraw.Draw(image)
    for y in range(0, h, 58):  # lap boards: a shadow under each lap, a lit edge above it
        draw.rectangle((0, y, w, y + 10), fill=(138, 126, 104))
        draw.line((0, y + 11, w, y + 11), fill=(224, 214, 194), width=2)
    draw.rectangle((40, 0, 300, h), fill=(108, 36, 32))  # front door
    draw.rectangle((72, 40, 268, 420), outline=(80, 24, 22), width=9)
    draw.rectangle((300, 0, 336, h), fill=(236, 234, 226))  # trim
    for y0 in (196, 312, 428):
        x = rng.randrange(470, 860)
        points = [(x, y0)] + [(x + s * 26, y0 + 18 + rng.randrange(-10, 14)) for s in range(1, 10)]
        draw.line(points, fill=(62, 50, 38), width=3)
    image = light(image, 1.08, 0.86, 0.88, 1.1)
    return vignette(image.filter(ImageFilter.GaussianBlur(0.6)), 0.3)


def scene_creased(rng: random.Random) -> Image.Image:
    image = shingles(rng, SIZE, tab=210, course=78, base=(104, 100, 96), three_tab=True)
    draw = ImageDraw.Draw(image)
    for _ in range(7):  # creases: pale lines where the tab folded back
        x, y = rng.randrange(80, 980), rng.randrange(80, 820)
        draw.line((x, y, x + rng.randrange(140, 220), y + rng.randrange(-6, 6)), fill=(172, 170, 164), width=4)
    draw.polygon([(520, 410), (730, 410), (748, 352), (502, 352)], fill=(58, 57, 56))  # lifted tab
    image = recede(image, 0.18)
    image = light(image, 0.84, 1.1)
    return vignette(image.filter(ImageFilter.GaussianBlur(0.8)), 0.4)


def scene_skylight(rng: random.Random) -> Image.Image:
    image = shingles(rng, SIZE, tab=200, course=74, base=(100, 97, 94), three_tab=True)
    draw = ImageDraw.Draw(image)
    draw.rectangle((380, 240, 820, 660), fill=(146, 148, 152))  # flashing
    glass = Image.new("RGB", (360, 340))
    gdraw = ImageDraw.Draw(glass)
    for y in range(340):
        v = int(80 + 80 * (1 - y / 340))
        gdraw.line((0, y, 360, y), fill=(v - 10, v + 18, v + 42))
    gdraw.polygon([(0, 0), (150, 0), (0, 170)], fill=(170, 194, 212))  # sky reflected in the glass
    image.paste(glass, (420, 280))
    draw.polygon([(780, 600), (868, 646), (854, 702), (790, 666)], fill=(184, 186, 190))  # bent corner
    image = recede(image, 0.14)
    image = light(image, 0.88, 1.08, 1.06, 0.9)
    return vignette(image.filter(ImageFilter.GaussianBlur(0.7)), 0.35)


SCENES = {"shingles": scene_shingles, "gutter": scene_gutter, "siding": scene_siding, "creased": scene_creased,
          "skylight": scene_skylight}


def write_photo(photo: Photo, path: Path) -> None:
    rng = random.Random(photo.file)
    image = SCENES[photo.scene](rng)
    exif = Image.Exif()
    exif[0x010F] = "Generated"  # Make
    exif[0x0110] = "Claimstack sample generator"  # Model
    exif.get_ifd(EXIF_IFD)[DATE_TIME_ORIGINAL] = photo.taken
    image.save(path, "JPEG", quality=84, exif=exif)
