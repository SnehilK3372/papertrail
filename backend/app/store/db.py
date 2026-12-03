"""SQLite store: master data (loaded from CSV), runs, the event log, checks, decisions, PO ledger, audit.

Decimals are stored as TEXT so no precision is ever lost.
"""
from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

from app.config import DB_PATH, MASTER_DIR

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors (
  vendor_id TEXT PRIMARY KEY, legal_name TEXT, aliases TEXT, pan TEXT, gstin TEXT, state_code TEXT,
  address TEXT, phone TEXT, email TEXT, bank_name TEXT, bank_account TEXT, ifsc TEXT, status TEXT,
  category TEXT, payment_terms_days INTEGER);
CREATE TABLE IF NOT EXISTS purchase_orders (
  po_no TEXT PRIMARY KEY, vendor_id TEXT, po_date TEXT, po_type TEXT, status TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS po_lines (
  po_no TEXT, line_no INTEGER, description TEXT, hsn_sac TEXT, uom TEXT, qty TEXT, unit_price TEXT,
  gst_rate TEXT, receipt TEXT, PRIMARY KEY (po_no, line_no));
CREATE TABLE IF NOT EXISTS grns (grn_no TEXT PRIMARY KEY, po_no TEXT, grn_date TEXT);
CREATE TABLE IF NOT EXISTS grn_lines (grn_no TEXT, po_no TEXT, line_no INTEGER, qty_received TEXT);

CREATE TABLE IF NOT EXISTS runs (
  id INTEGER PRIMARY KEY AUTOINCREMENT, file_name TEXT, file_path TEXT, file_sha256 TEXT, source TEXT,
  is_seed INTEGER DEFAULT 0, status TEXT, decision TEXT, primary_code TEXT, headline TEXT,
  vendor_id TEXT, vendor_name TEXT, invoice_number TEXT, invoice_canon TEXT, invoice_date TEXT,
  total TEXT, po_no TEXT, read_path TEXT, reader TEXT, started_at TEXT, finished_at TEXT,
  duration_ms INTEGER, llm_tokens INTEGER DEFAULT 0, llm_cost TEXT);
CREATE TABLE IF NOT EXISTS run_events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, seq INTEGER, ts TEXT, stage TEXT, type TEXT,
  status TEXT, summary TEXT, payload TEXT);
CREATE TABLE IF NOT EXISTS extractions (
  run_id INTEGER PRIMARY KEY, raw TEXT, normalized TEXT, verification TEXT, read_path TEXT, reader TEXT,
  model TEXT, prompt_version TEXT, source_text TEXT, words TEXT, pages TEXT);
CREATE TABLE IF NOT EXISTS check_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, stage TEXT, code TEXT, status TEXT, title TEXT,
  message TEXT, evidence TEXT, superseded INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS decisions (
  run_id INTEGER PRIMARY KEY, decision TEXT, primary_code TEXT, headline TEXT, reasons TEXT, owner TEXT,
  next_action TEXT, release_condition TEXT, policy_version TEXT, email_draft TEXT, match TEXT,
  decided_by TEXT, decided_at TEXT);
CREATE TABLE IF NOT EXISTS po_ledger (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, po_no TEXT, line_no INTEGER, qty TEXT,
  amount TEXT, service_period TEXT, state TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS human_actions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, actor TEXT, action TEXT, detail TEXT,
  comment TEXT, ts TEXT);
CREATE TABLE IF NOT EXISTS payment_queue (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id INTEGER, vendor_id TEXT, vendor_name TEXT,
  invoice_number TEXT, amount TEXT, due_date TEXT, bank_account_last4 TEXT, queued_at TEXT);
CREATE INDEX IF NOT EXISTS idx_events_run ON run_events(run_id, seq);
CREATE INDEX IF NOT EXISTS idx_ledger_po ON po_ledger(po_no, line_no);
CREATE INDEX IF NOT EXISTS idx_runs_vendor ON runs(vendor_id);
"""

TABLES_RUNTIME = ["runs", "run_events", "extractions", "check_results", "decisions", "po_ledger",
                  "human_actions", "payment_queue"]
TABLES_MASTER = ["vendors", "purchase_orders", "po_lines", "grns", "grn_lines"]


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, isolation_level=None, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=15000")
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def _migrate(conn: sqlite3.Connection) -> None:
    """Add columns introduced after a database was created (keeps old demo DBs working)."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(extractions)")}
    if "pages" not in cols:
        conn.execute("ALTER TABLE extractions ADD COLUMN pages TEXT")


def reset(conn: sqlite3.Connection, master_dir: Path | None = None) -> None:
    """Wipe all runs and reload master data from CSV."""
    for t in TABLES_RUNTIME + TABLES_MASTER:
        conn.execute(f"DELETE FROM {t}")
    conn.execute("DELETE FROM sqlite_sequence")
    load_master(conn, master_dir or MASTER_DIR)


def load_master(conn: sqlite3.Connection, master_dir: Path) -> None:
    files = {
        "vendors": "vendors.csv", "purchase_orders": "purchase_orders.csv", "po_lines": "po_lines.csv",
        "grns": "grns.csv", "grn_lines": "grn_lines.csv",
    }
    for table, name in files.items():
        with open(master_dir / name, newline="") as f:
            rows = list(csv.DictReader(f))
        if not rows:
            continue
        cols = list(rows[0].keys())
        conn.executemany(
            f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)})",
            [tuple(r[c] for c in cols) for r in rows],
        )


def dumps(obj) -> str:
    return json.dumps(obj, default=str)


def loads(text: str | None):
    return json.loads(text) if text else None
