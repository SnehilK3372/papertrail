"""Optimal one-to-one matching of invoice lines to PO lines (Hungarian algorithm).

similarity(i, j) = 0.60 * description similarity
                 + 0.25 * price closeness   (1 at equal price, 0 at >= 20% apart)
                 + 0.15 * same HSN/SAC code

A pair is accepted only if similarity >= min_sim AND (prices are within 20% OR descriptions are
nearly identical). The second condition stops a bundled line "40 chairs with installation, ₹2,85,000"
from being forced onto the single chair line priced ₹6,500 - that line goes to the bundle solver instead.
"""
from __future__ import annotations

from decimal import Decimal

import numpy as np
from scipy.optimize import linear_sum_assignment

from app.models import NormLine
from app.rules.text import similarity
from app.store.master import POLine

W_DESC, W_PRICE, W_HSN = 0.60, 0.25, 0.15


def price_closeness(inv_price: Decimal, po_price: Decimal) -> float:
    if po_price <= 0:
        return 0.0
    diff = abs(inv_price - po_price) / po_price
    return max(0.0, 1.0 - float(diff) / 0.20)


def pair_score(inv: NormLine, po: POLine) -> dict:
    desc = similarity(inv.description, po.description)
    price = price_closeness(inv.unit_price, po.unit_price)
    hsn = 1.0 if inv.hsn and po.hsn and inv.hsn[:4] == po.hsn[:4] else 0.0
    return {"desc": round(desc, 3), "price": round(price, 3), "hsn": hsn,
            "score": round(W_DESC * desc + W_PRICE * price + W_HSN * hsn, 3)}


def acceptable(s: dict, min_sim: float) -> bool:
    return s["score"] >= min_sim and (s["price"] > 0 or s["desc"] >= 0.80)


def assign(inv_lines: list[NormLine], po_lines: list[POLine], min_sim: float) -> tuple[list[dict], list[int], list[int]]:
    """Returns (pairs, unmatched invoice line idx, unmatched PO line_no)."""
    if not inv_lines or not po_lines:
        return [], [l.idx for l in inv_lines], [p.line_no for p in po_lines]
    scores = [[pair_score(i, p) for p in po_lines] for i in inv_lines]
    cost = np.array([[1.0 - s["score"] for s in row] for row in scores])
    rows, cols = linear_sum_assignment(cost)
    pairs, used_inv, used_po = [], set(), set()
    for r, c in zip(rows, cols):
        s = scores[r][c]
        if acceptable(s, min_sim):
            pairs.append({"inv_idx": inv_lines[r].idx, "po_line": po_lines[c].line_no, **s})
            used_inv.add(inv_lines[r].idx)
            used_po.add(po_lines[c].line_no)
    unmatched_inv = [l.idx for l in inv_lines if l.idx not in used_inv]
    unmatched_po = [p.line_no for p in po_lines if p.line_no not in used_po]
    return pairs, unmatched_inv, unmatched_po
