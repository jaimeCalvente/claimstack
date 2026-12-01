"""Text documents with a real text layer: policy declarations, engineer's letter, inspection
report, and the firm's reference material."""

from datetime import datetime, timedelta
from pathlib import Path

from reportlab.pdfgen.canvas import Canvas

from samplegen.claims import CARRIER, CARRIER_ADDRESS, Claim
from samplegen.figures import dec, fmt, price_lines, totals
from samplegen.pdfkit import HEIGHT, MARGIN, WIDTH, footer, new_canvas, text_lines, wrap

ENGINEER = "Ravi Patel, P.E."
ENGINEER_FIRM = "Patel Structural Engineering, PLLC"


def long_date(us_date: str) -> str:
    day = datetime.strptime(us_date, "%m/%d/%Y")
    return f"{day:%B} {day.day}, {day.year}"


def letter_date(us_date: str, days_after: int) -> str:
    day = datetime.strptime(us_date, "%m/%d/%Y") + timedelta(days=days_after)
    return f"{day:%m/%d/%Y}"


def draw_declarations(canvas: Canvas, claim: Claim, first_page: int, total: int) -> None:
    t = totals(claim, price_lines(claim))
    canvas.setFont("Helvetica-Bold", 13)
    canvas.drawString(MARGIN, HEIGHT - 56, CARRIER)
    canvas.setFont("Helvetica", 8.5)
    canvas.drawString(MARGIN, HEIGHT - 70, CARRIER_ADDRESS)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawRightString(WIDTH - MARGIN, HEIGHT - 56, "Homeowners Policy Declarations")
    y = text_lines(canvas, MARGIN, HEIGHT - 104, [
        f"Policy number: {claim.policy_number}",
        f"Named insured: {claim.insured}",
        f"Residence premises: {claim.address}, {claim.city}",
        f"Policy period: From {claim.policy_period[0]} to {claim.policy_period[1]} 12:01 a.m. standard time",
        "Form: HO-3 Special Form",
    ], size=10, leading=16)
    y -= 12
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, y, "Section I coverages")
    canvas.drawRightString(WIDTH - MARGIN, y, "Limit of liability")
    y -= 6
    canvas.line(MARGIN, y, WIDTH - MARGIN, y)
    y -= 16
    names = {"A": "Dwelling", "B": "Other Structures", "C": "Personal Property", "D": "Loss of Use"}
    canvas.setFont("Helvetica", 10)
    for letter, name in names.items():
        canvas.drawString(MARGIN, y, f"Coverage {letter} - {name}")
        canvas.drawRightString(WIDTH - MARGIN, y, f"${claim.coverage[letter]}")
        y -= 16
    y -= 14
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, y, "Deductibles")
    y -= 6
    canvas.line(MARGIN, y, WIDTH - MARGIN, y)
    y -= 16
    canvas.setFont("Helvetica", 10)
    canvas.drawString(MARGIN, y, "All other perils deductible")
    canvas.drawRightString(WIDTH - MARGIN, y, f"${claim.deductible_all_peril}")
    y -= 16
    canvas.drawString(MARGIN, y, f"Windstorm or hail deductible: {claim.wind_hail_pct}% of Coverage A")
    canvas.drawRightString(WIDTH - MARGIN, y, f"${fmt(t.policy_deductible)}")
    y -= 28
    if claim.mortgagee:
        y = text_lines(canvas, MARGIN, y, [f"Mortgagee: {claim.mortgagee}, its successors and assigns"], size=10)
    footer(canvas, f"{claim.policy_number}   Declarations", first_page, total)
    canvas.showPage()
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(MARGIN, HEIGHT - 56, "Forms and endorsements")
    text_lines(canvas, MARGIN, HEIGHT - 80, [
        "HO 00 03   Homeowners 3 - Special Form",
        "HO 04 96   No Section II - Liability Coverages for Home Day Care Business",
        "LP 12 04   Windstorm or Hail Percentage Deductible",
        "LP 15 10   Roof Surfacing Payment Schedule (not applicable to this policy)",
        "",
        "The windstorm or hail deductible applies to each loss caused by windstorm or hail. It is",
        "calculated as the percentage shown above multiplied by the Coverage A limit in effect on",
        "the date of loss. All other covered losses are subject to the all other perils deductible.",
        "",
        f"Annual premium: ${fmt(dec(claim.coverage['A']) * dec('0.0061'))}",
    ], size=9.5, leading=14)
    footer(canvas, f"{claim.policy_number}   Declarations", first_page + 1, total)
    canvas.showPage()


def draw_engineer_letter(canvas: Canvas, claim: Claim, first_page: int, total: int) -> None:
    sent = letter_date(claim.inspected, 6)
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(MARGIN, HEIGHT - 56, ENGINEER_FIRM)
    canvas.setFont("Helvetica", 8.5)
    canvas.drawString(MARGIN, HEIGHT - 70, "2100 Commerce Street, Suite 400, Dallas, TX 75201")
    y = text_lines(canvas, MARGIN, HEIGHT - 104, [
        long_date(sent),
        "",
        f"{CARRIER}, Property Claims",
        CARRIER_ADDRESS,
        "",
        f"Re: Claim {claim.number}, insured {claim.insured}",
        f"Property: {claim.address}, {claim.city}",
        f"Reported date of loss: {long_date(claim.date_of_loss)}",
    ], size=10, leading=14)
    y -= 10
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, y, "Purpose")
    y = text_lines(canvas, MARGIN, y - 15, wrap(
        f"We were asked to determine the cause and extent of damage to the roof and exterior of the "
        f"dwelling. The undersigned inspected the property on {long_date(claim.inspected)} with the insured "
        f"present.", 95), size=10, leading=14)
    y -= 10
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, y, "Observations")
    y -= 15
    for number, finding in enumerate(claim.findings, start=1):
        lines = wrap(finding.text, 90)
        y = text_lines(canvas, MARGIN, y, [f"{number}. {lines[0]}"] + [f"   {line}" for line in lines[1:]],
                       size=10, leading=14)
        y -= 4
    footer(canvas, f"{ENGINEER_FIRM}   {claim.number}", first_page, total)
    canvas.showPage()
    cause = claim.loss_type.lower()
    y = text_lines(canvas, MARGIN, HEIGHT - 60, ["Conclusion"], size=10, font="Helvetica-Bold")
    y = text_lines(canvas, MARGIN, y - 2, wrap(
        f"In our opinion the damage described above was caused by {cause} on or about "
        f"{long_date(claim.date_of_loss)}. We found no evidence of long-term deterioration or installation "
        f"defects that would account for it.", 95), size=10, leading=14)
    y -= 30
    text_lines(canvas, MARGIN, y, ["Respectfully submitted,", "", ENGINEER, f"Texas P.E. 118-{claim.number[-4:]}"],
               size=10, leading=14)
    footer(canvas, f"{ENGINEER_FIRM}   {claim.number}", first_page + 1, total)
    canvas.showPage()


def draw_inspection_report(canvas: Canvas, claim: Claim, first_page: int, total: int) -> None:
    canvas.setFont("Helvetica-Bold", 12)
    canvas.drawString(MARGIN, HEIGHT - 56, "Field Inspection Report")
    y = text_lines(canvas, MARGIN, HEIGHT - 84, [
        f"Claim number: {claim.number}",
        f"Insured: {claim.insured}",
        f"Property: {claim.address}, {claim.city}",
        f"Date of loss: {claim.date_of_loss}",
        f"Cause of loss: {claim.loss_type}",
        f"Inspected: {claim.inspected} by {claim.estimator}",
    ], size=10, leading=15)
    y -= 10
    canvas.setFont("Helvetica-Bold", 10)
    canvas.drawString(MARGIN, y, "Findings")
    y -= 15
    for finding in claim.findings:
        lines = wrap(finding.text, 92)
        y = text_lines(canvas, MARGIN, y, [f"- {lines[0]}"] + [f"  {line}" for line in lines[1:]], size=10,
                       leading=14)
    y -= 10
    text_lines(canvas, MARGIN, y, wrap(
        "Policy declarations were not in the file at the time of inspection; the deductible has not "
        "been confirmed.", 95), size=10, leading=14)
    footer(canvas, f"{claim.number}   Field inspection", first_page, total)
    canvas.showPage()


def write_declarations(claim: Claim, path: Path) -> None:
    canvas = new_canvas(path, f"Declarations {claim.policy_number}")
    draw_declarations(canvas, claim, 1, 2)
    canvas.save()


def write_engineer_letter(claim: Claim, path: Path) -> None:
    canvas = new_canvas(path, f"Engineer's report {claim.number}")
    draw_engineer_letter(canvas, claim, 1, 2)
    canvas.save()


def write_carrier_packet(claim: Claim, path: Path) -> None:
    """Declarations and engineer's letter in one file, as a carrier often sends them."""
    canvas = new_canvas(path, f"Documents from {CARRIER}, claim {claim.number}")
    draw_declarations(canvas, claim, 1, 4)
    draw_engineer_letter(canvas, claim, 3, 4)
    canvas.save()


def write_inspection_report(claim: Claim, path: Path) -> None:
    canvas = new_canvas(path, f"Field inspection {claim.number}")
    draw_inspection_report(canvas, claim, 1, 1)
    canvas.save()


REFERENCE = {
    "supplement_guidelines.pdf": ("Supplement requests: guidance for policyholders and their representatives", """
A supplement request asks the carrier to add items or amounts to an approved estimate. Send it in
writing with the claim number on every page.

Each requested item should name the estimate line it changes, or say that it is a new item, and should
point to the photo or report page that shows the damage.

Overhead and profit is normally included when the repair needs three or more trades working in
sequence, such as roofing, gutters and siding. Say which trades are involved.

Recoverable depreciation is released once repairs are completed. Send the final invoice and photos
of the completed work within 180 days of the actual cash value payment.

If a payment was calculated with the wrong deductible, include the declarations page that shows the
deductible in effect on the date of loss.
"""),
    "wind_hail_deductible_wording.pdf": ("Windstorm or hail percentage deductible: sample wording", """
The windstorm or hail deductible is the percentage shown in the declarations multiplied by the
Coverage A limit of liability in effect on the date of loss.

This deductible applies to direct physical loss caused by windstorm or hail. It replaces the all
other perils deductible for that loss; both deductibles are never applied to the same loss.

We will pay the actual cash value of the damage, less the deductible, until repair or replacement
is complete. We will then pay the remaining replacement cost, up to the limit of liability.
"""),
}


def write_reference(folder: Path) -> list[Path]:
    paths = []
    for name, (title, text) in REFERENCE.items():
        path = folder / name
        canvas = new_canvas(path, title)
        y = text_lines(canvas, MARGIN, HEIGHT - 60, [title], size=12, font="Helvetica-Bold") - 8
        for paragraph in text.strip().split("\n\n"):
            y = text_lines(canvas, MARGIN, y, wrap(" ".join(paragraph.split()), 95), size=10, leading=14) - 8
        footer(canvas, "Sample reference material (fictional)", 1, 1)
        canvas.showPage()
        canvas.save()
        paths.append(path)
    return paths
