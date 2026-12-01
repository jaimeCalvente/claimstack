"""An estimate report in the style of an Xactimate printout: a cover page, line items grouped by
area, and a summary page. The layout is our own; it only follows the usual column order."""

from pathlib import Path

from samplegen.claims import CARRIER, Claim
from samplegen.figures import Priced, Totals, fmt, price_lines, totals
from samplegen.pdfkit import HEIGHT, MARGIN, WIDTH, footer, new_canvas, text_lines

ROWS_PER_PAGE = 18
# Right edges of the number columns, left edges of the text columns.
COLUMNS = {"qty": 285, "unit": 289, "price": 345, "tax": 385, "op": 430, "rcv": 478, "dep": 524, "acv": 570}


def estimate_name(claim: Claim) -> str:
    last, first = claim.insured.split()[-1].upper(), claim.insured.split()[0][0].upper()
    return f"{last}_{first}_{claim.loss_type.upper()}"


def depreciation_text(p: Priced) -> str:
    # Recoverable depreciation in round brackets, non-recoverable in angle brackets.
    return f"({fmt(p.depreciation)})" if p.line.recoverable else f"<{fmt(p.depreciation)}>"


def _rows(priced: list[Priced]) -> list[tuple]:
    rows: list[tuple] = []
    areas: list[str] = []
    for p in priced:
        if p.line.area not in areas:
            areas.append(p.line.area)
    for area in areas:
        in_area = [p for p in priced if p.line.area == area]
        rows.append(("area", area))
        rows.extend(("line", p) for p in in_area)
        rows.append(("total", area, in_area))
    return rows


def _header(canvas, claim: Claim, title: str) -> float:
    canvas.setFont("Helvetica-Bold", 11)
    canvas.drawString(MARGIN, HEIGHT - 48, title)
    canvas.setFont("Helvetica", 8)
    canvas.drawRightString(WIDTH - MARGIN, HEIGHT - 48, f"{estimate_name(claim)}   Claim {claim.number}")
    canvas.line(MARGIN, HEIGHT - 54, WIDTH - MARGIN, HEIGHT - 54)
    return HEIGHT - 72


def _column_heads(canvas, y: float) -> float:
    canvas.setFont("Helvetica-Bold", 6.8)
    canvas.drawString(MARGIN, y, "#")
    canvas.drawString(58, y, "CAT")
    canvas.drawString(82, y, "DESCRIPTION")
    canvas.drawRightString(COLUMNS["qty"] + 18, y, "QUANTITY")
    canvas.drawRightString(COLUMNS["price"], y, "UNIT PRICE")
    canvas.drawRightString(COLUMNS["tax"], y, "TAX")
    canvas.drawRightString(COLUMNS["op"], y, "O&P")
    canvas.drawRightString(COLUMNS["rcv"], y, "RCV")
    canvas.drawRightString(COLUMNS["dep"], y, "DEPREC.")
    canvas.drawRightString(COLUMNS["acv"], y, "ACV")
    return y - 14


def _line_row(canvas, y: float, p: Priced) -> None:
    canvas.setFont("Helvetica", 7)
    canvas.drawString(MARGIN, y, str(p.number))
    canvas.drawString(58, y, p.line.cat)
    canvas.drawString(82, y, p.line.description)
    canvas.drawRightString(COLUMNS["qty"], y, fmt(p.quantity))
    canvas.drawString(COLUMNS["unit"], y, p.line.unit)
    canvas.drawRightString(COLUMNS["price"], y, fmt(p.unit_price))
    canvas.drawRightString(COLUMNS["tax"], y, fmt(p.tax))
    canvas.drawRightString(COLUMNS["op"], y, fmt(p.overhead_profit))
    canvas.drawRightString(COLUMNS["rcv"], y, fmt(p.rcv))
    canvas.drawRightString(COLUMNS["dep"], y, depreciation_text(p))
    canvas.drawRightString(COLUMNS["acv"], y, fmt(p.acv))


def _total_row(canvas, y: float, area: str, items: list[Priced]) -> None:
    canvas.setFont("Helvetica-Bold", 7)
    canvas.drawString(82, y, f"Totals: {area}")
    canvas.drawRightString(COLUMNS["tax"], y, fmt(sum(p.tax for p in items)))
    canvas.drawRightString(COLUMNS["op"], y, fmt(sum(p.overhead_profit for p in items)))
    canvas.drawRightString(COLUMNS["rcv"], y, fmt(sum(p.rcv for p in items)))
    canvas.drawRightString(COLUMNS["dep"], y, fmt(sum(p.depreciation for p in items)))
    canvas.drawRightString(COLUMNS["acv"], y, fmt(sum(p.acv for p in items)))


def _cover(canvas, claim: Claim) -> None:
    y = _header(canvas, claim, "Estimate of Building Damage")
    rows = [
        ("Insured", claim.insured),
        ("Property", f"{claim.address}, {claim.city}"),
        ("Claim number", claim.number),
        ("Policy number", claim.policy_number),
        ("Carrier", CARRIER),
        ("Type of loss", claim.loss_type),
        ("Date of loss", claim.date_of_loss),
        ("Date inspected", claim.inspected),
        ("Estimator", claim.estimator),
        ("Price list", claim.price_list),
        ("Estimate", estimate_name(claim)),
    ]
    y -= 10
    for label, value in rows:
        canvas.setFont("Helvetica-Bold", 10)
        canvas.drawString(MARGIN, y, f"{label}:")
        canvas.setFont("Helvetica", 10)
        canvas.drawString(MARGIN + 120, y, value)
        y -= 17
    y -= 12
    text_lines(canvas, MARGIN, y, [
        "This estimate is the estimator's opinion of the cost to repair the damage listed. It is not an",
        "authorisation to begin repairs and does not state whether the policy covers the damage.",
    ], size=8.5, leading=12)


def _summary(canvas, claim: Claim, t: Totals) -> None:
    y = _header(canvas, claim, "Summary for Dwelling") - 8
    deductible_label = f"Less Deductible ({t.deductible_pct}% wind/hail)"
    rows = [
        ("Line Item Total", fmt(t.line_items)),
        ("Material Sales Tax", fmt(t.tax)),
        ("Overhead & Profit", fmt(t.overhead_profit)),
        ("Replacement Cost Value", fmt(t.rcv)),
        ("Less Recoverable Depreciation", f"({fmt(t.recoverable)})"),
        ("Less Non-recoverable Depreciation", f"<{fmt(t.non_recoverable)}>"),
        ("Actual Cash Value", fmt(t.acv)),
        (deductible_label, f"({fmt(t.deductible)})"),
        ("Net Claim", fmt(t.net_claim)),
        ("Total Recoverable Depreciation", fmt(t.recoverable)),
        ("Net Claim if Depreciation is Recovered", fmt(t.net_if_recovered)),
    ]
    for label, value in rows:
        bold = label in ("Replacement Cost Value", "Actual Cash Value", "Net Claim")
        canvas.setFont("Helvetica-Bold" if bold else "Helvetica", 10)
        canvas.drawString(MARGIN + 20, y, label)
        canvas.drawRightString(WIDTH - MARGIN - 60, y, value)
        y -= 18
    y -= 14
    text_lines(canvas, MARGIN + 20, y, [
        "Depreciation in round brackets ( ) is recoverable once repairs are completed and invoiced.",
        "Depreciation in angle brackets < > is non-recoverable.",
        f"Prepared by {claim.estimator} for {CARRIER}.",
    ], size=8.5, leading=12)


def write_estimate(claim: Claim, path: Path) -> None:
    priced = price_lines(claim)
    rows = _rows(priced)
    pages = [rows[i:i + ROWS_PER_PAGE] for i in range(0, len(rows), ROWS_PER_PAGE)]
    total_pages = len(pages) + 2
    canvas = new_canvas(path, f"Estimate {estimate_name(claim)}")
    left = f"{estimate_name(claim)}   {claim.inspected}"
    _cover(canvas, claim)
    footer(canvas, left, 1, total_pages)
    canvas.showPage()
    for index, chunk in enumerate(pages, start=2):
        y = _column_heads(canvas, _header(canvas, claim, "Line Item Detail"))
        for row in chunk:
            if row[0] == "area":
                canvas.setFont("Helvetica-Bold", 8.5)
                canvas.drawString(MARGIN, y - 2, row[1])
                y -= 16
            elif row[0] == "line":
                _line_row(canvas, y, row[1])
                y -= 13
            else:
                _total_row(canvas, y, row[1], row[2])
                y -= 20
        footer(canvas, left, index, total_pages)
        canvas.showPage()
    _summary(canvas, claim, totals(claim, priced))
    footer(canvas, left, total_pages, total_pages)
    canvas.showPage()
    canvas.save()


def page_count(claim: Claim) -> int:
    rows = _rows(price_lines(claim))
    return (len(rows) + ROWS_PER_PAGE - 1) // ROWS_PER_PAGE + 2
