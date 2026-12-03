"""Stage 5 Match: find the PO, match lines (incl. bundles), check price, PO balance and receipts.

Checks
  PO-01 PO identified (explicit / inferred / confirmed)      PO-02 PO open and belongs to this vendor
  PO-03 every invoice line maps to the PO                     PO-04 price within tolerance
  PO-05 quantity within what is LEFT on the PO (ledger)
  GRN-01 billed <= received and not yet billed (goods, 3-way match)
  SVC-01 service period stated                                SVC-02 service period not billed before
"""
from __future__ import annotations

from decimal import Decimal

from app.matching import po_finder
from app.matching.bundles import find_subsets
from app.matching.lines import assign
from app.money import inr
from app.pipeline.context import Check, MatchResult, RunContext
from app.rules.dates import period_label
from app.store import ledger, master

CODES = [("PO-01", "PO identified"), ("PO-02", "PO open and belongs to vendor"), ("PO-03", "Lines match the PO"),
         ("PO-04", "Prices within tolerance"), ("PO-05", "Within PO balance"), ("GRN-01", "Goods received"),
         ("SVC-01", "Service period stated"), ("SVC-02", "Service period not billed before")]


def _skip_all(ctx: RunContext, reason: str, start: int = 0) -> str:
    for code, title in CODES[start:]:
        if not ctx.check(code):
            ctx.add(Check(code, "match", "skip", title, reason))
    return reason


def _find_po(ctx: RunContext) -> master.PO | None:
    inv, pol, conn, m = ctx.inv, ctx.policy, ctx.conn, ctx.match
    min_sim = float(pol.get("matching", "line_min_similarity"))
    confirmed = ctx.options.get("confirmed_po")
    if confirmed:
        po = master.po(conn, confirmed)
        m.how = "confirmed"
        ctx.add(Check("PO-01", "match", "pass", "PO identified",
                      f"{confirmed} confirmed by {ctx.options.get('actor', 'a reviewer')}", {"po": confirmed}))
        return po
    po = po_finder.explicit(conn, inv.po_reference_raw, inv.vendor_id)
    if po:
        m.how = "explicit"
        ctx.add(Check("PO-01", "match", "pass", "PO identified",
                      f"{po.po_no} quoted on the invoice (“{inv.po_reference_raw}”)", {"po": po.po_no}))
        return po

    cands = po_finder.infer(conn, inv, inv.vendor_id, min_sim, ctx.run_id)
    m.candidates = cands[:3]
    top = cands[0] if cands else None
    second = cands[1]["score"] if len(cands) > 1 else 0.0
    quoted = f"Reference “{inv.po_reference_raw}” matches no PO. " if inv.po_reference_raw else "No PO number on the invoice. "
    min_score, min_margin = float(pol.get("matching", "infer_min_score")), float(pol.get("matching", "infer_min_margin"))
    if top and top["score"] >= min_score and top["score"] - second >= min_margin:
        m.how, m.score = "inferred", top["score"]
        review = pol.get("matching", "inferred_po") == "review"
        ctx.add(Check("PO-01", "match", "warn" if review else "pass", "PO inferred",
                      f"{quoted}Best match {top['po_no']} (score {top['score']:.2f}; next best {second:.2f}) "
                      f"- needs a human to confirm" if review else f"{quoted}Matched {top['po_no']} by content",
                      {"candidates": m.candidates, "suggested_po": top["po_no"]}, note=not review))
        return master.po(conn, top["po_no"])
    best = f"best candidate {top['po_no']} scored {top['score']:.2f}" if top else "vendor has no open POs"
    ctx.add(Check("PO-01", "match", "fail", "No PO found",
                  f"{quoted}No open PO of this vendor matches well enough ({best}). No PO, no pay.",
                  {"candidates": m.candidates}))
    return None


def run(ctx: RunContext) -> str:
    inv, pol, conn = ctx.inv, ctx.policy, ctx.conn
    ctx.match = m = MatchResult()
    if inv.doc_type != "invoice":
        return _skip_all(ctx, "Skipped: not an invoice")
    if not ctx.vendor:
        return _skip_all(ctx, "Skipped: vendor not recognised")

    po = _find_po(ctx)
    if po is None:
        return _skip_all(ctx, "Skipped: no PO", start=1)
    m.po = po

    # PO-02
    problems = []
    if po.vendor_id != inv.vendor_id:
        problems.append(f"{po.po_no} belongs to vendor {po.vendor_id}, not {inv.vendor_id}")
    if po.status != "open":
        problems.append(f"{po.po_no} is {po.status}")
    ctx.add(Check("PO-02", "match", "fail" if problems else "pass", "PO open and belongs to vendor",
                  "; ".join(problems) or f"{po.po_no} is open and issued to {inv.vendor_name}"))
    if problems:
        return _skip_all(ctx, "Skipped: PO not usable", start=2)

    min_sim = float(pol.get("matching", "line_min_similarity"))
    billed_before = {l.line_no: ledger.billed_qty(conn, po.po_no, l.line_no, ctx.run_id) for l in po.lines}
    remaining = {l.line_no: l.qty - billed_before[l.line_no] for l in po.lines}

    # 5b optimal line assignment
    pairs, unmatched_inv, unmatched_po = assign(inv.lines, po.lines, min_sim)
    m.pairs = pairs
    allocations = []
    for p in pairs:
        line = inv.lines[p["inv_idx"]]
        allocations.append({"po_no": po.po_no, "line_no": p["po_line"], "qty": line.qty, "amount": line.amount,
                            "period": line.period, "inv_idx": line.idx, "kind": "direct"})

    # 5c bundled lines: subset-sum over the PO lines still open and not matched directly
    ambiguous = []
    bundle_tol = pol.dec("matching", "bundle_tolerance_inr")
    free_po = [n for n in unmatched_po if remaining[n] > 0]
    for idx in list(unmatched_inv):
        line = inv.lines[idx]
        items = [(n, remaining[n] * po.line(n).unit_price) for n in free_po]
        sols = find_subsets(items, line.amount, bundle_tol)
        if len(sols) == 1:
            covered = sols[0]
            parts = [f"{remaining[n]:g} × {po.line(n).description} ({inr(remaining[n] * po.line(n).unit_price)})"
                     for n in covered]
            m.bundles.append({"inv_idx": idx, "po_lines": covered, "amount": str(line.amount), "parts": parts})
            for n in covered:
                allocations.append({"po_no": po.po_no, "line_no": n, "qty": remaining[n],
                                    "amount": remaining[n] * po.line(n).unit_price, "period": line.period,
                                    "inv_idx": idx, "kind": "bundle"})
                free_po.remove(n)
            unmatched_inv.remove(idx)
        elif len(sols) > 1:
            ambiguous.append({"inv_idx": idx, "options": sols})
    m.unmatched = unmatched_inv
    m.allocations = allocations

    # PO-03 every line accounted for
    unmatched_value = sum((inv.lines[i].amount for i in unmatched_inv), Decimal(0))
    auto_max = pol.dec("tolerances", "unplanned_charges", "auto_max_inr")
    review_max = pol.dec("tolerances", "unplanned_charges", "review_max_inr")
    bundle_note = "; ".join(
        f"bundled line “{inv.lines[b['inv_idx']].description}” ({inr(Decimal(b['amount']))}) = what is left on PO "
        f"lines {' + '.join(map(str, b['po_lines']))}: {' + '.join(b['parts'])}"
        for b in m.bundles)
    if ambiguous:
        ctx.add(Check("PO-03", "match", "warn", "Bundled line is ambiguous",
                      f"Invoice line {ambiguous[0]['inv_idx'] + 1} could be several different combinations of PO "
                      f"lines {ambiguous[0]['options']} - a human must choose", {"ambiguous": ambiguous}))
    elif unmatched_inv:
        names = ", ".join(f"“{inv.lines[i].description}” {inr(inv.lines[i].amount)}" for i in unmatched_inv)
        status = "pass" if unmatched_value <= auto_max else "warn" if unmatched_value <= review_max else "fail"
        ctx.add(Check("PO-03", "match", status, "Lines not on the PO",
                      f"Not on {po.po_no}: {names}", {"unmatched": unmatched_inv}, note=status == "pass"))
    else:
        ctx.add(Check("PO-03", "match", "pass", "Lines match the PO",
                      f"{len(inv.lines)}/{len(inv.lines)} invoice lines matched to {po.po_no}"
                      + (f" · {bundle_note}" if bundle_note else ""), {"bundles": m.bundles},
                      note=bool(m.bundles)))

    # PO-04 price variance on direct matches
    auto_pct, auto_abs = pol.dec("tolerances", "price_variance", "auto_pct"), pol.dec("tolerances", "price_variance", "auto_abs_inr")
    review_pct = pol.dec("tolerances", "price_variance", "review_pct")
    rank = {"pass": 0, "warn": 1, "fail": 2}
    worst, worst_msg, notes = "pass", "", []
    for p in pairs:
        line, pol_line = inv.lines[p["inv_idx"]], po.line(p["po_line"])
        var = (line.unit_price - pol_line.unit_price) / pol_line.unit_price * 100
        diff = (line.unit_price - pol_line.unit_price) * line.qty
        p["variance_pct"] = float(round(var, 2))
        if var <= Decimal("0.0001"):
            if var < 0:
                notes.append(f"line {line.idx + 1} is {abs(var):.2f}% below PO")
            continue
        desc = (f"line {line.idx + 1} “{line.description}”: {inr(line.unit_price)} vs PO {inr(pol_line.unit_price)} "
                f"(+{var:.2f}%, {inr(diff)} on the line)")
        status = ("pass" if var <= auto_pct and diff <= auto_abs else "warn" if var <= review_pct else "fail")
        if status == "pass":
            notes.append(desc + f" - inside the {auto_pct}% auto band")
        elif rank[status] > rank[worst]:
            worst, worst_msg = status, desc
    if worst == "pass":
        msg = "; ".join(notes) if notes else ("All prices match the PO" if pairs else "No directly matched lines")
        ctx.add(Check("PO-04", "match", "pass", "Prices within tolerance", msg, note=bool(notes)))
    else:
        band = f"above the {auto_pct}% auto band, within {review_pct}%" if worst == "warn" else f"above {review_pct}%"
        ctx.add(Check("PO-04", "match", worst, "Price variance", f"{worst_msg} - {band}"))

    # PO-05 quantity within PO balance (bundles take exactly what remains, by construction)
    over = []
    for a in allocations:
        if a["kind"] != "direct":
            continue
        n = a["line_no"]
        if a["qty"] > remaining[n]:
            pl = po.line(n)
            over.append(f"PO line {n} “{pl.description}”: ordered {pl.qty:g}, already billed {billed_before[n]:g}, "
                        f"this invoice {a['qty']:g} → {a['qty'] - remaining[n]:g} beyond the PO")
    ctx.add(Check("PO-05", "match", "fail" if over else "pass", "Within PO balance",
                  "; ".join(over) or "Quantities fit within what is left on the PO",
                  {"before": {str(k): str(v) for k, v in billed_before.items()}}))

    # Receipts: GRN-01 for goods, SVC-01/02 for services billed by period
    short, no_period, rebilled = [], [], []
    for a in allocations:
        pl = po.line(a["line_no"])
        if pl.receipt == "grn":
            received = master.received_qty(conn, po.po_no, pl.line_no)
            free = received - billed_before[pl.line_no]
            if a["qty"] > free:
                short.append(f"“{pl.description}”: billed {a['qty']:g}, received {received:g}, "
                             f"already billed {billed_before[pl.line_no]:g} → {a['qty'] - max(free, 0):g} not received")
        elif pl.receipt == "period":
            if not a.get("period"):
                no_period.append(pl.description)
            else:
                done = ledger.billed_periods(conn, po.po_no, pl.line_no, ctx.run_id)
                if a["period"] in done:
                    prior = conn.execute("SELECT invoice_number FROM runs WHERE id=?", (done[a["period"]],)).fetchone()
                    rebilled.append(f"{period_label(a['period'])} was already billed on {po.po_no} by run "
                                    f"#{done[a['period']]} ({prior['invoice_number'] if prior else '?'})")
    has_grn = any(po.line(a["line_no"]).receipt == "grn" for a in allocations)
    has_period = any(po.line(a["line_no"]).receipt == "period" for a in allocations)
    if has_grn:
        ctx.add(Check("GRN-01", "match", "fail" if short else "pass", "Goods received (3-way match)",
                      "; ".join(short) or "Billed quantities are covered by goods receipts (GRN)"))
    else:
        ctx.add(Check("GRN-01", "match", "skip", "Goods received", "No goods lines needing a GRN"))
    if has_period:
        periods = sorted({period_label(a["period"]) for a in allocations if a.get("period")})
        ctx.add(Check("SVC-01", "match", "fail" if no_period else "pass", "Service period stated",
                      f"No service period stated for {', '.join(no_period)}" if no_period else
                      f"Service period: {', '.join(periods)}"))
        ctx.add(Check("SVC-02", "match", "fail" if rebilled else "pass", "Service period not billed before",
                      "; ".join(rebilled) or "This period has not been billed before on this PO"))
    else:
        for code, title in (("SVC-01", "Service period stated"), ("SVC-02", "Service period not billed before")):
            ctx.add(Check(code, "match", "skip", title, "No services billed by period"))

    for a in allocations:
        a["qty"], a["amount"] = str(a["qty"]), str(a["amount"])
    ctx.conn.execute("UPDATE runs SET po_no=? WHERE id=?", (po.po_no, ctx.run_id))
    flags = [c.title for c in ctx.stage_checks("match") if c.status in ("warn", "fail")]
    lines_txt = f"{len(inv.lines) - len(unmatched_inv)}/{len(inv.lines)} lines matched"
    return f"{po.po_no} ({m.how}) · {lines_txt}" + (f" · {'; '.join(flags)}" if flags else " · prices ✓ · receipts ✓")
