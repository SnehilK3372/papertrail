"""PO ledger: what has been billed against each PO line.

Entries move through states:
  reserved  - matched by an invoice that is pending (needs review / on hold)
  consumed  - matched by an approved invoice
  released  - the invoice was rejected after reserving (kept for audit)

"Billed" = reserved + consumed. Only the Act stage and human actions write here.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

ACTIVE = ("reserved", "consumed")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def billed_qty(conn: sqlite3.Connection, po_no: str, line_no: int, exclude_run: int | None = None) -> Decimal:
    rows = conn.execute(
        "SELECT qty FROM po_ledger WHERE po_no=? AND line_no=? AND state IN ('reserved','consumed') AND run_id != ?",
        (po_no, line_no, exclude_run or -1),
    )
    return sum((Decimal(r["qty"]) for r in rows), Decimal(0))


def billed_periods(conn: sqlite3.Connection, po_no: str, line_no: int, exclude_run: int | None = None) -> dict[str, int]:
    """period -> run_id that billed it."""
    rows = conn.execute(
        "SELECT service_period, run_id FROM po_ledger WHERE po_no=? AND line_no=? AND state IN ('reserved','consumed') "
        "AND service_period IS NOT NULL AND run_id != ?",
        (po_no, line_no, exclude_run or -1),
    )
    return {r["service_period"]: r["run_id"] for r in rows}


def write(conn: sqlite3.Connection, run_id: int, allocations: list[dict], state: str) -> None:
    for a in allocations:
        conn.execute(
            "INSERT INTO po_ledger (run_id, po_no, line_no, qty, amount, service_period, state, ts) VALUES (?,?,?,?,?,?,?,?)",
            (run_id, a["po_no"], a["line_no"], str(a["qty"]), str(a["amount"]), a.get("period"), state, now()),
        )


def transition(conn: sqlite3.Connection, run_id: int, new_state: str) -> int:
    cur = conn.execute("UPDATE po_ledger SET state=?, ts=? WHERE run_id=? AND state IN ('reserved','consumed')",
                       (new_state, now(), run_id))
    return cur.rowcount


def clear(conn: sqlite3.Connection, run_id: int) -> None:
    conn.execute("DELETE FROM po_ledger WHERE run_id=?", (run_id,))


def po_summary(conn: sqlite3.Connection, po) -> list[dict]:
    """Per PO line: ordered, billed (consumed / reserved), remaining, received."""
    from app.store.master import received_qty

    out = []
    for line in po.lines:
        rows = conn.execute("SELECT qty, state FROM po_ledger WHERE po_no=? AND line_no=?", (po.po_no, line.line_no))
        consumed = reserved = Decimal(0)
        for r in rows:
            if r["state"] == "consumed":
                consumed += Decimal(r["qty"])
            elif r["state"] == "reserved":
                reserved += Decimal(r["qty"])
        out.append({
            "line_no": line.line_no, "description": line.description, "ordered": line.qty,
            "consumed": consumed, "reserved": reserved, "remaining": line.qty - consumed - reserved,
            "received": received_qty(conn, po.po_no, line.line_no), "receipt": line.receipt,
            "unit_price": line.unit_price,
        })
    return out
