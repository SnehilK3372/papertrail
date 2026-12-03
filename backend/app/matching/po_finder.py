"""Find the purchase order an invoice belongs to.

1. Explicit: the invoice quotes a PO reference ('PO-2026-1050', '2026/1055', 'PO 1069').
2. Inferred: no usable reference. Score each OPEN PO of this vendor:

       S = 0.5 * s_lines + 0.3 * s_amount + 0.1 * s_date (+ 0.1 * s_ref when a partial reference exists)
       (re-normalised when there is no reference text at all)

   s_lines  : average similarity of the optimally matched invoice/PO line pairs (unmatched lines count 0)
   s_amount : can the PO's REMAINING balance cover this invoice? (1 = yes, fully)
   s_date   : PO dated before the invoice, within 120 days
   s_ref    : similarity of any partial reference digits to the PO number
"""
from __future__ import annotations

import sqlite3
from datetime import date

from rapidfuzz import fuzz

from app.models import NormInvoice
from app.rules.invoice_no import po_digits, po_key_matches
from app.store import ledger, master
from app.matching.lines import assign


def explicit(conn: sqlite3.Connection, ref: str | None, vendor_id: str | None) -> master.PO | None:
    if not ref:
        return None
    hits = [po for po in master.all_pos(conn) if po_key_matches(ref, po.po_no)]
    if not hits:
        return None
    own = [po for po in hits if po.vendor_id == vendor_id]
    return (own or hits)[0]


def remaining_value(conn, po: master.PO, exclude_run: int | None):
    total = 0
    for line in po.lines:
        rem = line.qty - ledger.billed_qty(conn, po.po_no, line.line_no, exclude_run)
        if rem > 0:
            total += rem * line.unit_price
    return total


def score_po(conn, inv: NormInvoice, po: master.PO, min_sim: float, exclude_run: int | None) -> dict:
    pairs, _, _ = assign(inv.lines, po.lines, min_sim)
    s_lines = sum(p["score"] for p in pairs) / max(1, len(inv.lines))
    rem = remaining_value(conn, po, exclude_run)
    s_amount = 1.0 if inv.subtotal <= 0 else min(1.0, float(rem / inv.subtotal)) if rem else 0.0
    po_date = date.fromisoformat(po.po_date)
    if inv.invoice_date is None:
        s_date = 0.5
    elif po_date > inv.invoice_date:
        s_date = 0.0
    else:
        s_date = 1.0 if (inv.invoice_date - po_date).days <= 120 else 0.5
    parts = {"lines": round(s_lines, 3), "amount": round(s_amount, 3), "date": s_date}
    if inv.po_reference_raw and po_digits(inv.po_reference_raw):
        s_ref = fuzz.ratio(po_digits(inv.po_reference_raw), po_digits(po.po_no)) / 100
        parts["ref"] = round(s_ref, 3)
        score = 0.5 * s_lines + 0.3 * s_amount + 0.1 * s_date + 0.1 * s_ref
    else:
        score = (0.5 * s_lines + 0.3 * s_amount + 0.1 * s_date) / 0.9
    return {"po_no": po.po_no, "score": round(score, 3), "parts": parts, "remaining_value": str(rem)}


def infer(conn: sqlite3.Connection, inv: NormInvoice, vendor_id: str, min_sim: float,
          exclude_run: int | None) -> list[dict]:
    candidates = []
    for po in master.pos_for_vendor(conn, vendor_id):
        if po.status != "open" or remaining_value(conn, po, exclude_run) <= 0:
            continue
        candidates.append(score_po(conn, inv, po, min_sim, exclude_run))
    return sorted(candidates, key=lambda c: c["score"], reverse=True)
