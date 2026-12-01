"""Scanned paper: pages drawn as images with Pillow and put in a PDF with no text layer, so
nothing can be checked against the text. Used for the adjuster's notes and the checks."""

import random
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont
from reportlab.lib.utils import ImageReader

from samplegen.claims import CARRIER, CARRIER_ADDRESS, Claim, Payment
from samplegen.figures import fmt, payment_amount
from samplegen.pdfkit import HEIGHT, WIDTH, new_canvas

ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
        "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = ["_", "_", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]


def _words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + _words(n % 100) if n % 100 else "")
    return _words(n // 1000) + " thousand" + (" " + _words(n % 1000) if n % 1000 else "")


def amount_in_words(amount: Decimal) -> str:
    dollars = int(amount)
    cents = int((amount - dollars) * 100)
    text = f"{_words(dollars)} and {cents:02d}/100 dollars"
    return text[0].upper() + text[1:]


def _font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.load_default(size=size)


def _age(image: Image.Image, seed: int) -> Image.Image:
    """Make a clean drawing look like a scan: slight tilt, blur, speckle."""
    rng = random.Random(seed)
    image = image.rotate(rng.uniform(-0.8, 0.8), resample=Image.Resampling.BICUBIC, expand=False,
                         fillcolor=(246, 244, 238))
    image = image.filter(ImageFilter.GaussianBlur(0.6))
    draw = ImageDraw.Draw(image)
    for _ in range(900):
        x, y = rng.randrange(image.width), rng.randrange(image.height)
        shade = rng.randrange(150, 215)
        draw.point((x, y), fill=(shade, shade, shade))
    return image.convert("L")


def check_image(payment: Payment, amount: Decimal, seed: int) -> Image.Image:
    image = Image.new("RGB", (1700, 760), (238, 242, 236))
    draw = ImageDraw.Draw(image)
    draw.rectangle((12, 12, 1688, 748), outline=(120, 140, 125), width=4)
    draw.text((60, 50), CARRIER, font=_font(46), fill=(30, 50, 40))
    draw.text((60, 108), CARRIER_ADDRESS, font=_font(26), fill=(60, 70, 65))
    draw.text((1290, 50), f"No. {payment.check_number}", font=_font(40), fill=(30, 30, 30))
    draw.text((1290, 130), f"Date {payment.paid_on}", font=_font(34), fill=(30, 30, 30))
    draw.text((60, 240), "Pay to the", font=_font(26), fill=(60, 70, 65))
    draw.text((60, 270), "order of", font=_font(26), fill=(60, 70, 65))
    draw.text((210, 252), payment.payee, font=_font(38), fill=(20, 20, 20))
    draw.line((200, 300, 1300, 300), fill=(90, 90, 90), width=2)
    draw.rectangle((1340, 236, 1640, 306), outline=(90, 90, 90), width=2)
    draw.text((1356, 248), f"$ {fmt(amount)}", font=_font(40), fill=(20, 20, 20))
    draw.text((60, 360), amount_in_words(amount), font=_font(34), fill=(20, 20, 20))
    draw.line((60, 404, 1640, 404), fill=(90, 90, 90), width=2)
    draw.text((60, 480), f"Memo  {payment.memo}", font=_font(30), fill=(40, 40, 40))
    draw.line((1100, 540, 1640, 540), fill=(90, 90, 90), width=2)
    draw.text((1200, 552), "Authorised signature", font=_font(22), fill=(80, 80, 80))
    draw.text((60, 650), f"C{payment.check_number}C  A111000614A  2210457783C", font=_font(36), fill=(30, 30, 30))
    return _age(image, seed)


def notes_image(lines: list[str], seed: int) -> Image.Image:
    image = Image.new("RGB", (1700, 2200), (248, 247, 240))
    draw = ImageDraw.Draw(image)
    for y in range(260, 2150, 72):
        draw.line((80, y + 50, 1640, y + 50), fill=(190, 205, 225), width=2)
    draw.line((200, 120, 200, 2150), fill=(225, 170, 170), width=3)
    y = 268
    for line in lines:
        draw.text((230, y), line, font=_font(44), fill=(35, 45, 90))
        y += 72
    return _age(image, seed)


def _image_pdf(path: Path, image: Image.Image, title: str, top_half: bool) -> None:
    canvas = new_canvas(path, title)
    if top_half:
        width = WIDTH - 72
        height = width * image.height / image.width
        canvas.drawImage(ImageReader(image), 36, HEIGHT - 60 - height, width, height)
    else:
        canvas.drawImage(ImageReader(image), 0, 0, WIDTH, HEIGHT)
    canvas.showPage()
    canvas.save()


def write_check_scan(claim: Claim, path: Path) -> None:
    payment = claim.check
    amount = payment_amount(claim, payment.amount)
    _image_pdf(path, check_image(payment, amount, seed=int(payment.check_number)), f"Scan {path.stem}", True)


def write_adjuster_notes(claim: Claim, path: Path) -> None:
    lines = [
        f"Field notes   {claim.number}   {claim.insured.split()[-1]}",
        f"{claim.inspected}  Inspected with insured on site. Hail.",
        "Roof: 8-12 hits per test sq, all slopes. Laminated comp.",
        "Soft metals: turtle vents and pipe jacks dented.",
        "Gutters dented front and right elevations.",
        "Front elev: 3 fiber cement boards cracked.",
        "Right elev: 12 window screens torn.",
        "Rear: fence pickets split.",
        "No interior damage found.",
        f"   {claim.estimator}",
    ]
    _image_pdf(path, notes_image(lines, seed=7), f"Scan {path.stem}", False)
