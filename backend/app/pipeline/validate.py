"""Stage 4 Validate: is this a complete, internally consistent tax invoice?"""
from __future__ import annotations

from decimal import Decimal

from app.models import InvoiceExtraction
from app.money import ZERO, close, inr
from app.pipeline.context import Check, RunContext
from app.policy import Policy

FIELD_LABELS = {"invoice_number": "invoice number", "invoice_date": "invoice date", "vendor": "vendor identity",
                "total": "total amount", "vendor_gstin": "vendor GSTIN", "bank_account_number": "bank account"}


def arithmetic_problems(ex: InvoiceExtraction, policy: Policy) -> list[str]:
    """Plain-English list of maths that doesn't add up, on the values AS PRINTED.
    Used by Validate, and by Read to trigger one targeted LLM re-read."""
    tol = policy.dec("tolerances", "rounding_inr")
    problems = []
    for i, li in enumerate(ex.line_items, start=1):
        if li.quantity is not None and li.unit_price is not None and li.amount is not None:
            expected = li.quantity * li.unit_price
            if not close(expected, li.amount, tol):
                problems.append(f"line {i}: {li.quantity} × {li.unit_price} = {expected:.2f}, but amount says {li.amount}")
    lines_sum = sum((li.amount or ZERO for li in ex.line_items), ZERO)
    tax = sum((v for v in (ex.cgst, ex.sgst, ex.igst) if v), ZERO)
    n_tol = tol * max(1, len(ex.line_items))
    if ex.line_items and ex.total is not None:
        if ex.amounts_include_tax:
            if not close(lines_sum, ex.total, n_tol):
                problems.append(f"lines add up to {lines_sum:.2f} but total says {ex.total}")
        else:
            if ex.subtotal is not None and not close(lines_sum, ex.subtotal, n_tol):
                problems.append(f"lines add up to {lines_sum:.2f} but subtotal says {ex.subtotal}")
    if ex.total is not None and ex.subtotal is not None and tax and not close(ex.subtotal + tax, ex.total, n_tol):
        problems.append(f"subtotal {ex.subtotal} + tax {tax:.2f} = {ex.subtotal + tax:.2f}, but total says {ex.total}")
    return problems


def run(ctx: RunContext) -> str:
    ex, inv, pol = ctx.extraction, ctx.inv, ctx.policy

    # DOC-02 document type
    if inv.doc_type != "invoice":
        ctx.add(Check("DOC-02", "validate", "fail", "Not a tax invoice",
                      f"This document is a {inv.doc_type.replace('_', ' ')}, not a tax invoice - nothing to pay.",
                      {"doc_type": inv.doc_type}))
    else:
        ctx.add(Check("DOC-02", "validate", "pass", "Tax invoice", "Document is a tax invoice"))

    # DOC-01 required fields
    missing = [k for k, v in {"invoice_number": inv.invoice_number, "invoice_date": inv.invoice_date,
                              "vendor": inv.vendor_gstin or inv.vendor_name, "total": inv.total}.items() if not v]
    if missing:
        names = ", ".join(FIELD_LABELS[m] for m in missing)
        ctx.add(Check("DOC-01", "validate", "fail", "Required fields missing",
                      f"Missing {names}. A tax invoice without these isn't valid (and can't support input tax "
                      f"credit) - ask the vendor for a corrected invoice.", {"missing": missing}))
    else:
        ctx.add(Check("DOC-01", "validate", "pass", "Required fields present",
                      "Invoice number, date, vendor and total are present"))

    # DOC-03 / DOC-04 arithmetic on printed values
    problems = arithmetic_problems(ex, pol)
    line_problems = [p for p in problems if p.startswith("line ")]
    total_problems = [p for p in problems if not p.startswith("line ")]
    ctx.add(Check("DOC-03", "validate", "fail" if line_problems else "pass", "Line maths",
                  "; ".join(line_problems) or "Every line: quantity × rate = amount", {"problems": line_problems}))
    ctx.add(Check("DOC-04", "validate", "fail" if total_problems else "pass", "Totals reconcile",
                  "; ".join(total_problems) or
                  (f"Lines + tax = total ({inr(inv.total)})" if inv.total is not None else "No total to reconcile"),
                  {"problems": total_problems}))

    # DOC-05 critical fields verified against the document text
    critical = pol.get("extraction", "critical_fields", default=[])
    unverified = [f for f in critical if ctx.verification.get(f, {}).get("status") == "unverified"]
    if unverified:
        ctx.add(Check("DOC-05", "validate", "warn", "Some values not verified",
                      "Could not find these values in the document text - please verify by eye: "
                      + ", ".join(FIELD_LABELS.get(f, f) for f in unverified), {"fields": unverified}))
    else:
        n = sum(1 for v in ctx.verification.values() if v.get("status") == "verified")
        ctx.add(Check("DOC-05", "validate", "pass", "Values verified against the document",
                      f"{n} extracted values found in the document text"))

    # TAX-01 GST type fits the supply
    if inv.doc_type == "invoice" and inv.vendor_gstin and inv.tax_total > 0:
        intra = inv.vendor_gstin[:2] == pol.buyer_state
        if intra:
            ok = inv.igst == 0 and inv.cgst > 0 and close(inv.cgst, inv.sgst, Decimal("0.01"))
            expect = "CGST + SGST (same state)"
        else:
            ok = inv.cgst == 0 and inv.sgst == 0 and inv.igst > 0
            expect = "IGST (inter-state)"
        ctx.add(Check("TAX-01", "validate", "pass" if ok else "fail", "GST type",
                      f"Supply from state {inv.vendor_gstin[:2]} to {pol.buyer_state} → {expect}"
                      + ("" if ok else f", but invoice charges CGST {inv.cgst}, SGST {inv.sgst}, IGST {inv.igst}")))
    else:
        ctx.add(Check("TAX-01", "validate", "skip", "GST type", "No GST charged or no vendor GSTIN"))

    # TAX-02 legal slab for the invoice date
    slabs = pol.gst_slabs(inv.invoice_date)
    bad = sorted({str(l.rate) for l in inv.lines if l.rate is not None and l.rate.normalize() not in
                  [s.normalize() for s in slabs]})
    ctx.add(Check("TAX-02", "validate", "fail" if bad else "pass", "GST rate is a legal slab",
                  f"Rate(s) {', '.join(bad)}% not in slabs {[float(s) for s in slabs]} for this date" if bad else
                  f"Rates valid for {inv.invoice_date or 'this date'} (slabs {', '.join(f'{s:g}' for s in slabs)}%)"))

    # TAX-03 tax amount = base x rate
    if inv.lines and all(l.rate is not None for l in inv.lines) and inv.tax_total:
        expected = sum((l.amount * l.rate / 100 for l in inv.lines), ZERO)
        tol = pol.dec("tolerances", "rounding_inr") * max(1, len(inv.lines))
        ok = close(expected, inv.tax_total, tol)
        ctx.add(Check("TAX-03", "validate", "pass" if ok else "fail", "Tax amount",
                      f"Tax {inr(inv.tax_total)} = taxable value × rate" if ok else
                      f"Tax charged {inr(inv.tax_total)} but taxable value × rate = {inr(expected)}"))
    else:
        ctx.add(Check("TAX-03", "validate", "skip", "Tax amount", "No per-line rate to recompute tax"))

    fails = [c for c in ctx.stage_checks("validate") if c.status in ("fail", "warn")]
    return "; ".join(c.title for c in fails) if fails else "Complete tax invoice · maths ✓ · GST ✓"
