"""Facts from CSV files, read by code: a payment ledger, or an estimate's line items exported as
CSV. Each value's quote is its raw CSV row, so the same quote check applies as for PDFs."""

import csv

from claimstack.models import Check, DocKind, Document, Fact, SourceFile
from claimstack.text import parse_date

# Column names seen in ledgers and estimate exports, mapped to our field names.
PAYMENT_COLUMNS = {"date": "paid_on", "paid_on": "paid_on", "payer": "payer", "amount": "amount",
                   "reference": "reference", "check_number": "check_number", "check": "check_number"}
LINE_COLUMNS = {"#": "number", "line": "number", "area": "room", "room": "room", "cat": "category",
                "category": "category", "description": "description", "quantity": "quantity", "qty": "quantity",
                "unit": "unit", "unit price": "unit_price", "unit_price": "unit_price", "tax": "tax",
                "o&p": "overhead_profit", "overhead_profit": "overhead_profit", "rcv": "rcv",
                "deprec.": "depreciation", "depreciation": "depreciation", "acv": "acv"}


def _rows(source: SourceFile) -> tuple[list[str], list[tuple[str, list[str]]]]:
    lines = [line for line in source.pages[0].text.splitlines() if line.strip()]
    header = [name.strip().lower() for name in next(csv.reader(lines[:1]))]
    return header, [(line, next(csv.reader([line]))) for line in lines[1:]]


def _fact(doc: Document, field: str, value: str, quote: str) -> Fact:
    return Fact(id=f"{doc.id}/{field}", document_id=doc.id, field=field, value=value, page=1, quote=quote,
                check=Check.UNCHECKED)


def payment_ledger_facts(doc: Document, source: SourceFile) -> list[Fact]:
    header, rows = _rows(source)
    facts = []
    for number, (raw, cells) in enumerate(rows, start=1):
        for name, cell in zip(header, cells, strict=False):
            field = PAYMENT_COLUMNS.get(name)
            if not field or not cell.strip():
                continue
            value = cell.strip()
            if field == "paid_on" and (day := parse_date(value)):
                value = day.isoformat()
            facts.append(_fact(doc, f"payment.{number}.{field}", value, raw))
    return facts


def estimate_csv_facts(doc: Document, source: SourceFile) -> list[Fact]:
    header, rows = _rows(source)
    facts = []
    for index, (raw, cells) in enumerate(rows, start=1):
        row = {LINE_COLUMNS[name]: cell.strip() for name, cell in zip(header, cells, strict=False)
               if name in LINE_COLUMNS}
        number = row.pop("number", "") or str(index)
        for field, value in row.items():
            if field == "depreciation":
                kind = "non_recoverable" if value.startswith("<") else "recoverable"
                facts.append(_fact(doc, f"line.{number}.depreciation_type", kind, raw))
            facts.append(_fact(doc, f"line.{number}.{field}", value.strip("()<>"), raw))
    return facts


def csv_facts(doc: Document, source: SourceFile) -> list[Fact]:
    if doc.kind == DocKind.PAYMENT:
        return payment_ledger_facts(doc, source)
    if doc.kind == DocKind.ESTIMATE:
        return estimate_csv_facts(doc, source)
    return []
