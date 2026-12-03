"""Data shapes shared across the pipeline.

InvoiceExtraction is what a *reader* (LLM, offline, or oracle) produces: values as printed on the page,
each with evidence of where it was read. Normalised/derived values live in NormInvoice.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.money import to_dec

DocType = Literal["invoice", "credit_note", "proforma", "quotation", "statement", "other"]


def _dec(v):
    return to_dec(v)


class Evidence(BaseModel):
    field: str            # e.g. "total", "invoice_number", "line_items[1].unit_price"
    quote: str            # text copied from the document
    page: int = 1


class LineItem(BaseModel):
    description: str = ""
    hsn_sac: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    tax_rate_pct: Decimal | None = None
    service_period: str | None = None

    _num = field_validator("quantity", "unit_price", "amount", "tax_rate_pct", mode="before")(_dec)

    @field_validator("hsn_sac", mode="before")
    @classmethod
    def _hsn(cls, v):
        return None if v in (None, "") else str(v)


class InvoiceExtraction(BaseModel):
    doc_type: DocType = "invoice"
    vendor_name: str | None = None
    vendor_gstin: str | None = None
    buyer_gstin: str | None = None
    invoice_number: str | None = None
    invoice_date: str | None = None          # as printed; parsed in Understand
    due_date: str | None = None
    po_reference_raw: str | None = None      # verbatim; None if absent (never guessed)
    currency: str = "INR"
    amounts_include_tax: bool = False
    service_period: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal: Decimal | None = None
    cgst: Decimal | None = None
    sgst: Decimal | None = None
    igst: Decimal | None = None
    total: Decimal | None = None
    bank_account_number: str | None = None
    bank_ifsc: str | None = None
    notes: str | None = None
    evidence: list[Evidence] = Field(default_factory=list)

    _num = field_validator("subtotal", "cgst", "sgst", "igst", "total", mode="before")(_dec)

    @field_validator("bank_account_number", mode="before")
    @classmethod
    def _acct(cls, v):
        if v in (None, ""):
            return None
        digits = "".join(ch for ch in str(v) if ch.isdigit())
        return digits or None

    def evidence_for(self, name: str) -> Evidence | None:
        return next((e for e in self.evidence if e.field == name), None)


@dataclass
class NormLine:
    idx: int
    description: str
    hsn: str | None
    qty: Decimal
    unit_price: Decimal          # pre-tax
    amount: Decimal              # pre-tax
    rate: Decimal | None         # GST %
    period: str | None           # 'YYYY-MM' for services
    printed_unit_price: Decimal | None = None
    printed_amount: Decimal | None = None


@dataclass
class NormInvoice:
    doc_type: str
    vendor_id: str | None
    vendor_name: str | None
    vendor_gstin: str | None
    invoice_number: str | None
    invoice_canon: str | None
    invoice_date: date | None
    po_reference_raw: str | None
    incl_tax: bool
    lines: list[NormLine]
    subtotal: Decimal            # pre-tax total
    cgst: Decimal
    sgst: Decimal
    igst: Decimal
    tax_total: Decimal
    total: Decimal | None
    bank_account: str | None
    bank_ifsc: str | None
    service_period: str | None
    vendor_resolved_by: str | None = None
    notes: list[str] = field(default_factory=list)
