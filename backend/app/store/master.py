"""Read-only queries over master data (vendor master, PO register, GRN log)."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class POLine:
    po_no: str
    line_no: int
    description: str
    hsn: str | None
    uom: str
    qty: Decimal
    unit_price: Decimal
    rate: Decimal
    receipt: str             # grn | period | none

    @property
    def value(self) -> Decimal:
        return self.qty * self.unit_price


@dataclass
class PO:
    po_no: str
    vendor_id: str
    po_date: str
    po_type: str
    status: str
    note: str
    lines: list[POLine]

    def line(self, line_no: int) -> POLine:
        return next(l for l in self.lines if l.line_no == line_no)


def vendor(conn: sqlite3.Connection, vendor_id: str) -> dict | None:
    row = conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (vendor_id,)).fetchone()
    return _vendor(row) if row else None


def vendors(conn: sqlite3.Connection) -> list[dict]:
    return [_vendor(r) for r in conn.execute("SELECT * FROM vendors ORDER BY vendor_id")]


def _vendor(row) -> dict:
    d = dict(row)
    d["aliases"] = [a for a in (d.get("aliases") or "").split("|") if a]
    return d


def _po(conn, row) -> PO:
    lines = [
        POLine(po_no=r["po_no"], line_no=r["line_no"], description=r["description"], hsn=r["hsn_sac"] or None,
               uom=r["uom"], qty=Decimal(r["qty"]), unit_price=Decimal(r["unit_price"]),
               rate=Decimal(r["gst_rate"]), receipt=r["receipt"])
        for r in conn.execute("SELECT * FROM po_lines WHERE po_no=? ORDER BY line_no", (row["po_no"],))
    ]
    return PO(po_no=row["po_no"], vendor_id=row["vendor_id"], po_date=row["po_date"], po_type=row["po_type"],
              status=row["status"], note=row["note"] or "", lines=lines)


def po(conn: sqlite3.Connection, po_no: str) -> PO | None:
    row = conn.execute("SELECT * FROM purchase_orders WHERE po_no=?", (po_no,)).fetchone()
    return _po(conn, row) if row else None


def all_pos(conn: sqlite3.Connection) -> list[PO]:
    return [_po(conn, r) for r in conn.execute("SELECT * FROM purchase_orders ORDER BY po_no")]


def pos_for_vendor(conn: sqlite3.Connection, vendor_id: str) -> list[PO]:
    rows = conn.execute("SELECT * FROM purchase_orders WHERE vendor_id=? ORDER BY po_date", (vendor_id,))
    return [_po(conn, r) for r in rows]


def received_qty(conn: sqlite3.Connection, po_no: str, line_no: int) -> Decimal:
    rows = conn.execute("SELECT qty_received FROM grn_lines WHERE po_no=? AND line_no=?", (po_no, line_no))
    return sum((Decimal(r["qty_received"]) for r in rows), Decimal(0))


def grns_for(conn: sqlite3.Connection, po_no: str) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM grns WHERE po_no=? ORDER BY grn_date", (po_no,))]
