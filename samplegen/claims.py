"""The three fictional claims the sample documents are drawn from.

Everything here is invented. Money is written as strings; the generator turns it into
Decimal and works out each line's tax, O&P, RCV and ACV.
"""

from dataclasses import dataclass, field
from decimal import Decimal

CARRIER = "Lone Prairie Mutual"
CARRIER_ADDRESS = "PO Box 4410, Austin, TX 78765"


@dataclass(frozen=True)
class Line:
    area: str
    cat: str
    description: str
    quantity: str
    unit: str
    unit_price: str  # "balance" on the line that makes the demo totals come out exactly
    material: str  # share of the price that is taxable material (0 for labour-only lines)
    depreciation: str  # share of RCV, a fixed amount like "330.00", or "balance"
    recoverable: bool = True
    component: str = "other"


@dataclass(frozen=True)
class Finding:
    component: str
    location: str
    text: str


@dataclass(frozen=True)
class Photo:
    file: str
    taken: str  # EXIF format, YYYY:MM:DD HH:MM:SS
    scene: str  # which drawing in photos.py
    caption: str
    location: str
    component: str
    damage: str
    lines: list[int]  # estimate line numbers the photo supports


@dataclass(frozen=True)
class Payment:
    paid_on: str
    payer: str
    payee: str
    amount: str
    reference: str
    check_number: str
    memo: str


@dataclass(frozen=True)
class Claim:
    number: str
    insured: str
    address: str
    city: str
    policy_number: str
    loss_type: str
    date_of_loss: str  # MM/DD/YYYY, as US documents print it
    inspected: str
    estimator: str
    price_list: str
    tax_rate: str
    op_rate: str  # "0" means the estimate leaves overhead and profit out
    lines: list[Line]
    coverage: dict[str, str]
    policy_period: tuple[str, str]
    mortgagee: str
    deductible_all_peril: str = "2,500.00"
    wind_hail_pct: str = "1"
    estimate_deductible_pct: str | None = None  # when the estimate deducts a different percentage
    findings: list[Finding] = field(default_factory=list)
    photos: list[Photo] = field(default_factory=list)
    payments: list[Payment] = field(default_factory=list)
    check: Payment | None = None  # the payment shown on a scanned check
    has_policy: bool = True
    has_engineer: bool = False
    has_inspection_report: bool = False
    has_adjuster_notes: bool = False


WHITAKER = Claim(
    number="CLM-26-0871",
    insured="Jordan Whitaker",
    address="418 Larkspur Lane",
    city="Plano, TX 75023",
    policy_number="LPM-HO-4471902",
    loss_type="Hail",
    date_of_loss="09/03/2026",
    inspected="09/12/2026",
    estimator="Dana Reyes",
    price_list="TXDA8X_SEP26",
    tax_rate="0.0825",
    op_rate="0.20",
    coverage={"A": "385,000.00", "B": "38,500.00", "C": "192,500.00", "D": "77,000.00"},
    policy_period=("03/15/2026", "03/15/2027"),
    mortgagee="Northside Home Lending",
    lines=[
        Line("Roof", "RFG", "Tear off comp. shingles - Laminated", "47.90", "SQ", "74.18",
             "0", "0.18", component="roof covering"),
        Line("Roof", "RFG", "Laminated - comp. shingle rfg. - w/out felt", "54.33", "SQ", "312.45",
             "0.45", "balance", component="roof covering"),
        Line("Roof", "RFG", "Roofing felt - synthetic underlayment", "47.90", "SQ", "41.62",
             "0.45", "0.18", component="roof covering"),
        Line("Roof", "RFG", "Drip edge", "332.00", "LF", "3.12", "0.45", "0.18", component="flashing"),
        Line("Roof", "RFG", "Hip / Ridge cap - comp. shingles", "146.00", "LF", "8.74",
             "0.45", "0.18", component="roof covering"),
        Line("Roof", "RFG", "Flashing - pipe jack", "5.00", "EA", "62.15", "0.45", "0.18", component="flashing"),
        Line("Roof", "RFG", "Roof vent - turtle type - Metal", "7.00", "EA", "88.40", "0.45", "0.18",
             component="vents"),
        Line("Roof", "RFG", "Steep roof charge - 7/12 - 9/12 slope", "27.10", "SQ", "61.37",
             "0", "0.18", component="roof covering"),
        Line("Roof", "RFG", "High roof charge - 2 stories or greater", "18.60", "SQ", "18.92",
             "0", "0.18", component="roof covering"),
        Line("Roof", "RFG", "Step flashing", "72.00", "LF", "11.42", "0.45", "0.18", component="flashing"),
        Line("Roof", "RFG", "Ice & water barrier", "420.00", "SF", "2.21", "0.45", "0.18",
             component="roof covering"),
        Line("Roof", "RFG", "Remove and reset satellite dish", "1.00", "EA", "balance", "0", "0.18"),
        Line("Gutters", "GTR", 'Gutter / downspout - aluminum - up to 5"', "212.00", "LF", "10.86",
             "0.45", "0.12", component="gutters"),
        Line("Front Elevation", "SDG", 'Siding - fiber cement - 8.25" lap', "180.00", "SF",
             "6.92", "0.45", "0.10", component="siding"),
        Line("Front Elevation", "PNT", "Paint siding - 2 coats", "960.00", "SF", "1.48", "0.30", "0.10",
             component="siding"),
        Line("Right Elevation", "WDW", "Window screen, 10 - 16 SF", "12.00", "EA", "61.20", "0.45", "330.00",
             recoverable=False, component="screens"),
        Line("Rear Elevation", "FEN", "Wood fence 6' high - cedar - replace pickets", "96.00", "LF",
             "38.75", "0.45", "1,120.00", recoverable=False, component="fence"),
    ],
    findings=[
        Finding("roof covering", "roof", "Hail impacts of 1 to 1.5 inches were found on all slopes, with "
                "8 to 12 bruises per 10 by 10 foot test square."),
        Finding("vents", "roof", "Metal turtle vents and pipe jack flashings show hail dents consistent "
                "with the same storm."),
        Finding("gutters", "all", "Aluminium gutters and downspouts are dented along the front and right "
                "elevations."),
        Finding("siding", "front", "Three fiber cement lap boards on the front elevation are cracked at "
                "impact points."),
    ],
    photos=[
        Photo("IMG_0412.jpg", "2026:09:12 10:14:03", "shingles", "Hail bruising inside a marked test square",
              "roof", "roof covering", "hail impacts", [1, 2, 3]),
        Photo("IMG_0415.jpg", "2026:09:12 10:31:47", "gutter", "Dented aluminium gutter, front elevation",
              "front", "gutters", "dents", [13]),
        Photo("IMG_0419.jpg", "2026:09:12 10:52:10", "siding", "Cracked lap boards beside the front door",
              "front", "siding", "cracks", [14, 15]),
    ],
    payments=[
        Payment("09/26/2026", "Lone Prairie Mutual", "Jordan Whitaker and Northside Home Lending",
                "29,640.00", "CLM-26-0871-P1", "50214", "ACV payment, dwelling"),
    ],
    check=Payment("09/26/2026", "Lone Prairie Mutual", "Jordan Whitaker and Northside Home Lending",
                  "29,640.00", "CLM-26-0871-P1", "50214", "Claim CLM-26-0871 dwelling ACV"),
    has_engineer=True,
    has_adjuster_notes=True,
)

CASTILLO = Claim(
    number="CLM-26-0944",
    insured="Renee Castillo",
    address="72 Brookhollow Drive",
    city="McKinney, TX 75070",
    policy_number="LPM-HO-5208813",
    loss_type="Wind",
    date_of_loss="08/18/2026",
    inspected="08/27/2026",
    estimator="Field desk, Lone Prairie Mutual",
    price_list="TXDA8X_AUG26",
    tax_rate="0.0825",
    op_rate="0",
    coverage={"A": "320,000.00", "B": "32,000.00", "C": "160,000.00", "D": "64,000.00"},
    policy_period=("06/01/2026", "06/01/2027"),
    mortgagee="Collin County Savings",
    estimate_deductible_pct="2",
    lines=[
        Line("Roof", "RFG", "Tear off comp. shingles - 3 tab", "27.30", "SQ", "68.40",
             "0", "0.22", component="roof covering"),
        Line("Roof", "RFG", "3 tab - 25 yr. - comp. shingle rfg. - w/out felt", "30.67", "SQ", "286.10",
             "0.45", "0.22", component="roof covering"),
        Line("Roof", "RFG", "Roofing felt - 15 lb.", "27.30", "SQ", "38.95", "0.45", "0.22",
             component="roof covering"),
        Line("Roof", "RFG", "Drip edge", "214.00", "LF", "3.12", "0.45", "0.22", component="flashing"),
        Line("Roof", "RFG", "Ridge cap - composition shingles", "72.00", "LF", "7.96", "0.45", "0.22",
             component="roof covering"),
        Line("Roof", "RFG", "Flashing - pipe jack", "3.00", "EA", "62.15", "0.45", "0.22", component="flashing"),
        Line("Front Elevation", "GTR", 'Gutter / downspout - aluminum - up to 5"', "64.00", "LF",
             "10.86", "0.45", "0.15", component="gutters"),
        Line("Left Elevation", "SDG", "Siding - vinyl", "140.00", "SF", "5.84", "0.45", "0.15",
             component="siding"),
        Line("Left Elevation", "PNT", "Paint exterior trim - 2 coats", "120.00", "LF", "2.31", "0.30", "0.15",
             component="siding"),
    ],
    findings=[
        Finding("roof covering", "roof", "Wind has creased and lifted 3 tab shingles on the south and west "
                "slopes; the shingles no longer seal."),
        Finding("gutters", "rear", "The rear elevation gutter has pulled away from the fascia and two "
                "downspout sections are detached."),
        Finding("skylight", "roof", "The step flashing around the kitchen skylight is bent and no longer "
                "sheds water."),
    ],
    photos=[
        Photo("IMG_2207.jpg", "2026:08:27 15:02:44", "creased", "Creased and lifted shingles, west slope",
              "roof", "roof covering", "wind creasing", [1, 2]),
        Photo("IMG_2213.jpg", "2026:08:27 15:20:09", "skylight", "Bent step flashing at the kitchen skylight",
              "roof", "skylight", "bent flashing", []),
    ],
    payments=[
        Payment("09/04/2026", "Lone Prairie Mutual", "Renee Castillo and Collin County Savings",
                "balance", "CLM-26-0944-P1", "49877", "ACV payment, dwelling"),
    ],
    has_engineer=True,
)

BENTON = Claim(
    number="CLM-26-1012",
    insured="Harold Benton",
    address="9 Cedar Ridge Court",
    city="Allen, TX 75013",
    policy_number="LPM-HO-3390275",
    loss_type="Hail",
    date_of_loss="10/02/2026",
    inspected="10/09/2026",
    estimator="Dana Reyes",
    price_list="TXDA8X_OCT26",
    tax_rate="0.0825",
    op_rate="0.20",
    coverage={"A": "298,000.00", "B": "29,800.00", "C": "149,000.00", "D": "59,600.00"},
    policy_period=("01/10/2026", "01/10/2027"),
    mortgagee="",
    lines=[
        Line("Roof", "RFG", "Tear off comp. shingles - Laminated", "24.10", "SQ", "74.18",
             "0", "0.14", component="roof covering"),
        Line("Roof", "RFG", "Laminated - comp. shingle rfg. - w/out felt", "27.33", "SQ", "312.45", "0.45",
             "0.14", component="roof covering"),
        Line("Roof", "RFG", "Roofing felt - synthetic underlayment", "24.10", "SQ", "41.62", "0.45", "0.14",
             component="roof covering"),
        Line("Roof", "RFG", "Hip / Ridge cap - comp. shingles", "84.00", "LF", "8.74",
             "0.45", "0.14", component="roof covering"),
        Line("Roof", "RFG", "Roof vent - ridge vent - aluminum", "38.00", "LF", "11.65", "0.45", "0.14",
             component="vents"),
        Line("Roof", "RFG", "Flashing - pipe jack", "4.00", "EA", "62.15", "0.45", "0.14", component="flashing"),
        Line("Gutters", "GTR", 'Gutter / downspout - aluminum - up to 5"', "148.00", "LF", "10.86", "0.45",
             "0.10", component="gutters"),
        Line("Right Elevation", "WDW", "Window screen, 10 - 16 SF", "6.00", "EA", "61.20", "0.45", "0.10",
             component="screens"),
    ],
    findings=[
        Finding("roof covering", "roof", "Hail bruising with granule loss on all four slopes, 9 to 11 hits "
                "per test square."),
        Finding("gutters", "all", "Gutters dented on every elevation."),
    ],
    photos=[
        Photo("IMG_3301.jpg", "2026:10:09 09:41:18", "shingles", "Hail bruising on the north slope",
              "roof", "roof covering", "hail impacts", [1, 2]),
        Photo("IMG_3308.jpg", "2026:10:09 09:58:52", "gutter", "Dented gutter, right elevation",
              "right", "gutters", "dents", [7]),
    ],
    check=Payment("10/21/2026", "Lone Prairie Mutual", "Harold Benton", "balance", "CLM-26-1012-P1", "51877",
                  "Claim CLM-26-1012 dwelling ACV"),
    has_policy=False,
    has_inspection_report=True,
)

CLAIMS = [WHITAKER, CASTILLO, BENTON]

# The demo claim must come out at exactly these figures, which match the approved UI mockup.
WHITAKER_TARGETS = {
    "rcv": Decimal("48312.40"),
    "recoverable": Decimal("8420.15"),
    "non_recoverable": Decimal("1450.00"),
    "acv": Decimal("38442.25"),
}
