"""Stage 3 Understand: normalise values and work out who the vendor is.

* money -> Decimal, dates -> date, invoice number -> canonical form
* vendor: GSTIN exact match first, then fuzzy name match against legal names and aliases
* GST-inclusive prices -> pre-tax (PO prices are always pre-tax), per line:  base = printed / (1 + r/100)
"""
from __future__ import annotations

from dataclasses import asdict
from decimal import Decimal

from app.models import InvoiceExtraction, NormInvoice, NormLine
from app.store.db import dumps
from app.money import ZERO, q2, inr
from app.pipeline.context import RunContext
from app.rules import gstin as gst
from app.rules.dates import parse_date, parse_period
from app.rules.invoice_no import canonical
from app.rules.text import name_similarity
from app.store import master


def resolve_vendor(conn, ex: InvoiceExtraction) -> tuple[dict | None, str | None]:
    vendors = master.vendors(conn)
    if ex.vendor_gstin:
        hit = next((v for v in vendors if v["gstin"] == ex.vendor_gstin), None)
        if hit:
            return hit, "gstin"
    best, best_score = None, 0.0
    for v in vendors:
        for name in [v["legal_name"], *v["aliases"]]:
            s = name_similarity(ex.vendor_name, name)
            if s > best_score:
                best, best_score = v, s
    if best and best_score >= 0.90:
        return best, f"name ({best_score:.0%})"
    return None, None


def header_rate(ex: InvoiceExtraction) -> Decimal | None:
    base = ex.subtotal
    tax = sum((v for v in (ex.cgst, ex.sgst, ex.igst) if v), ZERO)
    if not ex.amounts_include_tax and base is None and ex.line_items:
        base = sum((li.amount or ZERO for li in ex.line_items), ZERO)
    if base and tax:
        return (tax / base * 100).quantize(Decimal("0.01"))
    return None


def normalize(ex: InvoiceExtraction, vendor: dict | None, resolved_by: str | None) -> NormInvoice:
    rate_h = header_rate(ex)
    notes = []
    lines = []
    for i, li in enumerate(ex.line_items):
        rate = li.tax_rate_pct if li.tax_rate_pct is not None else rate_h
        qty = li.quantity if li.quantity not in (None, ZERO) else Decimal(1)
        unit = li.unit_price
        amount = li.amount
        if unit is None and amount is not None:
            unit = amount / qty
        if amount is None and unit is not None:
            amount = qty * unit
        unit, amount = unit or ZERO, amount or ZERO
        if ex.amounts_include_tax:
            if rate is None:
                notes.append(f"Line {i + 1}: prices include tax but no rate found; left as printed")
                base_unit, base_amount = unit, amount
            else:
                factor = 1 + rate / 100
                base_unit, base_amount = q2(unit / factor), q2(amount / factor)
        else:
            base_unit, base_amount = unit, amount
        lines.append(NormLine(idx=i, description=li.description, hsn=li.hsn_sac, qty=qty,
                              unit_price=base_unit, amount=base_amount, rate=rate,
                              period=parse_period(li.service_period or ex.service_period),
                              printed_unit_price=li.unit_price, printed_amount=li.amount))
    cgst, sgst, igst = ex.cgst or ZERO, ex.sgst or ZERO, ex.igst or ZERO
    tax_total = cgst + sgst + igst
    subtotal = ex.subtotal if ex.subtotal is not None else sum((l.amount for l in lines), ZERO)
    total = ex.total if ex.total is not None else (subtotal + tax_total if lines else None)
    if ex.amounts_include_tax:
        notes.append(f"Prices include GST → converted to pre-tax (taxable value {inr(subtotal)})")
    return NormInvoice(
        doc_type=ex.doc_type, vendor_id=vendor["vendor_id"] if vendor else None,
        vendor_name=vendor["legal_name"] if vendor else ex.vendor_name, vendor_gstin=ex.vendor_gstin,
        invoice_number=ex.invoice_number, invoice_canon=canonical(ex.invoice_number),
        invoice_date=parse_date(ex.invoice_date), po_reference_raw=ex.po_reference_raw,
        incl_tax=ex.amounts_include_tax, lines=lines, subtotal=subtotal, cgst=cgst, sgst=sgst, igst=igst,
        tax_total=tax_total, total=total, bank_account=ex.bank_account_number,
        bank_ifsc=gst.normalize_ifsc(ex.bank_ifsc) or ex.bank_ifsc,
        service_period=parse_period(ex.service_period), vendor_resolved_by=resolved_by, notes=notes,
    )


def run(ctx: RunContext) -> str:
    vendor, how = resolve_vendor(ctx.conn, ctx.extraction)
    ctx.vendor = vendor
    ctx.inv = normalize(ctx.extraction, vendor, how)
    inv = ctx.inv
    ctx.conn.execute("UPDATE extractions SET normalized=? WHERE run_id=?", (dumps(asdict(inv)), ctx.run_id))
    ctx.conn.execute(
        "UPDATE runs SET vendor_id=?, vendor_name=?, invoice_number=?, invoice_canon=?, invoice_date=?, total=? WHERE id=?",
        (inv.vendor_id, inv.vendor_name, inv.invoice_number, inv.invoice_canon,
         inv.invoice_date.isoformat() if inv.invoice_date else None, str(inv.total) if inv.total else None,
         ctx.run_id))
    who = f"{vendor['vendor_id']} {vendor['legal_name']} (by {how})" if vendor else "vendor not recognised"
    tax_note = " · prices incl. GST → pre-tax" if inv.incl_tax else ""
    return f"{who} · {len(inv.lines)} line(s) · pre-tax {inr(inv.subtotal)}{tax_note}"
