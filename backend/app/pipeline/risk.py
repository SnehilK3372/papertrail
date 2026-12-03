"""Stage 6 Risk & duplicates.

VEN-01 vendor known · VEN-02 vendor approved · VEN-03 GSTIN valid and matches master
RSK-01 bank details match master (never pay to bank details taken from an invoice)
DUP-02 same vendor + same canonical invoice number · DUP-03 lookalike (amount + lines + period/date)
"""
from __future__ import annotations

import json
from datetime import date
from decimal import Decimal

from app.money import inr
from app.pipeline.context import Check, RunContext
from app.rules import gstin as gst
from app.rules.dates import period_label
from app.rules.text import similarity


def _mask(acct: str | None) -> str:
    return f"…{acct[-4:]}" if acct else "—"


def _vendor_checks(ctx: RunContext) -> None:
    inv, v = ctx.inv, ctx.vendor
    if not v:
        ctx.add(Check("VEN-01", "risk", "fail", "Vendor not in master",
                      f"“{inv.vendor_name or inv.vendor_gstin or 'unknown'}” is not in the vendor master. "
                      "Procurement must onboard (KYC, GSTIN, bank verification) before any payment."))
        for code, title in (("VEN-02", "Vendor approved"), ("VEN-03", "GSTIN matches master"),
                            ("RSK-01", "Bank details match master")):
            ctx.add(Check(code, "risk", "skip", title, "Vendor not recognised"))
        return
    ctx.add(Check("VEN-01", "risk", "pass", "Vendor known",
                  f"{v['vendor_id']} {v['legal_name']} (matched by {inv.vendor_resolved_by})"))
    if v["status"] != "approved":
        ctx.add(Check("VEN-02", "risk", "fail", "Vendor blocked",
                      f"{v['legal_name']} is marked “{v['status']}” in the vendor master - do not pay."))
    else:
        ctx.add(Check("VEN-02", "risk", "pass", "Vendor approved", "Vendor status is approved"))

    g = inv.vendor_gstin
    if not g:
        ctx.add(Check("VEN-03", "risk", "warn", "No GSTIN on invoice", "The invoice shows no vendor GSTIN"))
    elif not gst.is_valid(g):
        ctx.add(Check("VEN-03", "risk", "warn", "GSTIN check digit invalid",
                      f"{g} fails the GSTIN checksum - a typo or misread; verify against the PDF"))
    elif g == v["gstin"]:
        ctx.add(Check("VEN-03", "risk", "pass", "GSTIN matches master", f"{g} is valid and matches the vendor master"))
    elif gst.pan(g) == gst.pan(v["gstin"]):
        ctx.add(Check("VEN-03", "risk", "warn", "GSTIN from another state",
                      f"{g} is the same company (PAN {gst.pan(g)}) but registered in state {g[:2]}, master has "
                      f"{v['gstin'][:2]} - confirm which registration supplied the goods (affects GST type)"))
    else:
        ctx.add(Check("VEN-03", "risk", "fail", "GSTIN belongs to another entity",
                      f"{g} has PAN {gst.pan(g)}, but {v['legal_name']} has PAN {gst.pan(v['gstin'])}"))

    acct, ifsc = ctx.inv.bank_account, ctx.inv.bank_ifsc
    if not acct and not ifsc:
        ctx.add(Check("RSK-01", "risk", "pass", "No bank details on invoice",
                      "Payment will use the bank account in the vendor master"))
    elif (acct and acct != v["bank_account"]) or (ifsc and ifsc != v["ifsc"]):
        ctx.add(Check("RSK-01", "risk", "fail", "Bank details changed",
                      f"Invoice asks for payment to {_mask(acct)} ({ifsc or '?'}), but the vendor master has "
                      f"{_mask(v['bank_account'])} ({v['ifsc']}). Changed bank details on an invoice are a classic "
                      f"payment-fraud pattern - never pay to them without a call-back on the number on file.",
                      {"invoice_account": _mask(acct), "invoice_ifsc": ifsc, "master_account": _mask(v["bank_account"]),
                       "master_ifsc": v["ifsc"], "phone_on_file": v["phone"]}))
    else:
        ctx.add(Check("RSK-01", "risk", "pass", "Bank details match master",
                      f"Account {_mask(acct)} / {ifsc} matches the vendor master"))


def _priors(ctx: RunContext) -> list[dict]:
    rows = ctx.conn.execute(
        "SELECT r.id, r.invoice_number, r.invoice_canon, r.invoice_date, r.total, r.decision, e.normalized "
        "FROM runs r JOIN extractions e ON e.run_id = r.id "
        "WHERE r.vendor_id = ? AND r.id != ? AND r.decision IS NOT NULL AND r.decision != 'REJECTED'",
        (ctx.inv.vendor_id, ctx.run_id)).fetchall()
    return [dict(r) for r in rows]


def _line_overlap(a: list[dict], b: list[dict]) -> float:
    if not a:
        return 0.0
    hits = 0
    for la in a:
        if any(similarity(la["description"], lb["description"]) >= 0.9 and
               abs(Decimal(la["amount"]) - Decimal(lb["amount"])) <= 1 for lb in b):
            hits += 1
    return hits / len(a)


def _duplicate_checks(ctx: RunContext) -> None:
    inv, pol = ctx.inv, ctx.policy
    if inv.doc_type != "invoice" or not inv.vendor_id:
        for code, title in (("DUP-02", "Invoice number not seen before"), ("DUP-03", "Not a lookalike")):
            ctx.add(Check(code, "risk", "skip", title, "Not an invoice from a known vendor"))
        return
    priors = _priors(ctx)

    same_no = [p for p in priors if inv.invoice_canon and p["invoice_canon"] == inv.invoice_canon]
    if not inv.invoice_canon:
        ctx.add(Check("DUP-02", "risk", "skip", "Invoice number not seen before", "No invoice number to compare"))
    elif same_no:
        p = same_no[0]
        ctx.add(Check("DUP-02", "risk", "fail", "Duplicate invoice number",
                      f"“{inv.invoice_number}” is the same invoice as “{p['invoice_number']}” (run #{p['id']}, "
                      f"{p['decision'].lower().replace('_', ' ')}) - both normalise to {inv.invoice_canon}",
                      {"original_run": p["id"], "original_number": p["invoice_number"]}))
    else:
        ctx.add(Check("DUP-02", "risk", "pass", "Invoice number not seen before",
                      f"No earlier invoice from this vendor normalises to {inv.invoice_canon}"))

    pct = pol.dec("duplicates", "lookalike_amount_pct")
    min_overlap = float(pol.get("duplicates", "lookalike_line_overlap"))
    window = int(pol.get("duplicates", "goods_window_days"))
    my_lines = [{"description": l.description, "amount": str(l.amount)} for l in inv.lines]
    my_periods = {l.period for l in inv.lines if l.period}
    lookalike, recurring = None, []
    for p in priors:   # includes same-number priors on purpose: a renumbered re-send must still be caught
        if not p["total"] or not inv.total:
            continue
        if abs(Decimal(p["total"]) - inv.total) / inv.total * 100 > pct:
            continue
        norm = json.loads(p["normalized"]) if p["normalized"] else {"lines": []}
        if _line_overlap(my_lines, norm["lines"]) < min_overlap:
            continue
        their_periods = {l.get("period") for l in norm["lines"] if l.get("period")}
        if my_periods or their_periods:
            if my_periods & their_periods:
                lookalike = (p, f"same service period {', '.join(period_label(x) for x in my_periods & their_periods)}")
                break
            recurring.append(p)
        else:
            d1 = inv.invoice_date
            d2 = date.fromisoformat(p["invoice_date"]) if p["invoice_date"] else None
            if d1 and d2 and abs((d1 - d2).days) <= window:
                lookalike = (p, f"invoice dates {abs((d1 - d2).days)} days apart")
                break
    if lookalike:
        p, why = lookalike
        ctx.add(Check("DUP-03", "risk", "fail", "Looks like an earlier invoice",
                      f"Same vendor, same amount ({inr(inv.total)}), same lines and {why} as "
                      f"“{p['invoice_number']}” (run #{p['id']})", {"original_run": p["id"]}))
    elif recurring:
        last = max(recurring, key=lambda r: r["id"])
        ctx.add(Check("DUP-03", "risk", "pass", "Recurring, not a duplicate",
                      f"Same amount and lines as “{last['invoice_number']}” (run #{last['id']}) but a different "
                      f"service period ({', '.join(period_label(x) for x in sorted(my_periods))}) - a recurring "
                      f"invoice, not a duplicate", note=True))
    else:
        ctx.add(Check("DUP-03", "risk", "pass", "Not a lookalike", "No earlier invoice with the same amount and lines"))


def run(ctx: RunContext) -> str:
    _vendor_checks(ctx)
    _duplicate_checks(ctx)
    flags = [c.title for c in ctx.stage_checks("risk") if c.status in ("warn", "fail")]
    return "; ".join(flags) if flags else "Vendor approved · GSTIN ✓ · bank ✓ · no duplicates"
