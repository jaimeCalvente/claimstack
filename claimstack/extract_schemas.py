"""What Claude must return for each kind of document (structured outputs).

Field descriptions end up in the JSON schema Claude receives, so they double as instructions.
Every value that matters comes with the page it is on and a quote that code will check.
"""

from typing import Literal

from pydantic import BaseModel, Field

Component = Literal["roof covering", "flashing", "vents", "gutters", "siding", "screens", "windows", "skylight",
                    "fence", "interior", "other"]
Location = Literal["roof", "front", "rear", "left", "right", "interior", "all"]

QUOTE = "The exact words on that page that show the value, copied character for character; one line or row"
PAGE = "Page number, counting from 1 at the first page you were shown"


class Quoted(BaseModel):
    value: str = Field(description="Dates as YYYY-MM-DD, amounts as printed without the dollar sign")
    page: int = Field(description=PAGE)
    quote: str = Field(description=QUOTE)


class EstimateLine(BaseModel):
    number: int = Field(description="The line number printed on the row")
    room: str = Field(description="The area heading the line is listed under, such as Roof or Front Elevation")
    category: str
    description: str
    quantity: str
    unit: str
    unit_price: str
    tax: str
    overhead_profit: str
    rcv: str
    depreciation: str = Field(description="The amount without its brackets")
    depreciation_type: Literal["recoverable", "non_recoverable"] = Field(
        description="recoverable when printed in round brackets, non_recoverable in angle brackets")
    acv: str
    component: Component = Field(description="Your label for what the line repairs")
    page: int = Field(description=PAGE)
    quote: str = Field(description="The whole printed row, copied character for character")


class EstimateSummary(BaseModel):
    line_item_total: Quoted | None
    tax: Quoted | None
    overhead_profit: Quoted | None
    rcv: Quoted | None = Field(description="Replacement cost value")
    recoverable_depreciation: Quoted | None
    non_recoverable_depreciation: Quoted | None
    acv: Quoted | None = Field(description="Actual cash value")
    deductible: Quoted | None = Field(description="The deductible the estimate subtracts, if it shows one")
    net_claim: Quoted | None


class EstimateExtraction(BaseModel):
    claim_number: Quoted | None
    insured: Quoted | None
    property_address: Quoted | None
    policy_number: Quoted | None
    carrier: Quoted | None = Field(description="The insurance company")
    date_of_loss: Quoted | None
    cause_of_loss: Quoted | None = Field(description="The type of loss as printed, such as Hail or Wind")
    lines: list[EstimateLine]
    summary: EstimateSummary


class PolicyExtraction(BaseModel):
    policy_number: Quoted | None
    insured: Quoted | None
    property_address: Quoted | None
    period_start: Quoted | None
    period_end: Quoted | None
    coverage_a: Quoted | None = Field(description="Coverage A, dwelling limit")
    coverage_b: Quoted | None
    coverage_c: Quoted | None
    coverage_d: Quoted | None
    deductible_all_peril: Quoted | None
    deductible_wind_hail_pct: Quoted | None = Field(description="The percentage as a number, such as 1 for 1%")
    deductible_wind_hail_amount: Quoted | None = Field(description="Only if the amount itself is printed")
    mortgagee: Quoted | None


class Finding(BaseModel):
    text: str = Field(description="The observation in the document's own words")
    component: Component = Field(description="Your label for the damaged part")
    location: Location = Field(description="Your label for where it is; all when it is everywhere")
    is_damage: bool = Field(description="False when the observation says there is no damage")
    page: int = Field(description=PAGE)
    quote: str = Field(description=QUOTE)


class ReportExtraction(BaseModel):
    author: Quoted | None = Field(description="The person who wrote or signed it")
    report_date: Quoted | None = Field(description="The date of the report, or of the inspection for field notes")
    date_of_loss: Quoted | None
    cause_of_loss: Quoted | None = Field(description="The cause the report gives, as printed")
    findings: list[Finding]


class PaymentItem(BaseModel):
    paid_on: Quoted | None
    payer: Quoted | None
    amount: Quoted | None
    reference: Quoted | None
    check_number: Quoted | None


class PaymentExtraction(BaseModel):
    payments: list[PaymentItem]


class PhotoExtraction(BaseModel):
    caption: str = Field(description="One plain sentence saying what the photo shows")
    location: Location
    component: Component
    damage_type: str = Field(description="A few words, such as hail impacts or dents")
    lines: list[int] = Field(description="Numbers of the estimate lines this photo supports; empty if none")
