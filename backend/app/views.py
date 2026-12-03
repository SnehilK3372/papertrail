"""Read models for the UI: everything a screen needs, in one JSON shape per screen."""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal

from app.config import DATA, ROOT
from app.pipeline.context import STAGES
from app.store import ledger, master
from app.store.db import loads

FIELD_LABELS = [
    ("vendor_gstin", "Vendor GSTIN"), ("invoice_number", "Invoice number"), ("invoice_date", "Invoice date"),
    ("po_reference_raw", "PO reference"), ("subtotal", "Taxable value"), ("cgst", "CGST"), ("sgst", "SGST"),
    ("igst", "IGST"), ("total", "Total"), ("bank_account_number", "Bank account"), ("bank_ifsc", "IFSC"),
]
STATUS_RANK = {"pass": 0, "skip": 0, "warn": 1, "fail": 2}
REASON_LABELS = {
    "PO-01": "No PO quoted on the invoice", "PO-02": "PO closed or another vendor's", "PO-03": "Lines not on the PO",
    "PO-04": "Price above the PO", "PO-05": "Billed beyond the PO", "GRN-01": "Goods not received yet",
    "SVC-01": "Service period missing", "SVC-02": "Service period already billed", "DUP-01": "Same file uploaded twice",
    "DUP-02": "Duplicate invoice number", "DUP-03": "Looks like an earlier invoice", "RSK-01": "Bank details changed",
    "VEN-01": "Vendor not in the master", "VEN-02": "Vendor is blocked", "VEN-03": "GSTIN doesn't match",
    "DOC-01": "Required details missing", "DOC-02": "Not a tax invoice", "DOC-03": "Line maths doesn't add up",
    "DOC-04": "Totals don't add up", "DOC-05": "Values not found on the page", "TAX-01": "Wrong GST type",
    "TAX-02": "GST rate isn't a legal slab", "TAX-03": "Tax amount is off", "POL-01": "Above the approval limit",
    "SYS-01": "Processing error",
}


def _mask(v):
    return f"…{str(v)[-4:]}" if v else None


def _age(ts: str | None) -> str:
    if not ts:
        return ""
    then = datetime.fromisoformat(ts)
    mins = int((datetime.now(timezone.utc) - then).total_seconds() // 60)
    if mins < 1:
        return "just now"
    if mins < 60:
        return f"{mins} min"
    if mins < 60 * 24:
        return f"{mins // 60} h"
    return f"{mins // (60 * 24)} d"


def run_summary(r: sqlite3.Row) -> dict:
    return {
        "id": r["id"], "file": r["file_name"], "status": r["status"], "is_seed": bool(r["is_seed"]),
        "source": r["source"], "decision": r["decision"], "primary_code": r["primary_code"], "headline": r["headline"],
        "vendor_id": r["vendor_id"], "vendor": r["vendor_name"], "invoice_number": r["invoice_number"],
        "invoice_date": r["invoice_date"], "total": r["total"], "po": r["po_no"], "read_path": r["read_path"],
        "reader": r["reader"], "started_at": r["started_at"], "duration_ms": r["duration_ms"], "age": _age(r["started_at"]),
    }


def runs_list(conn, limit: int = 500) -> list[dict]:
    rows = conn.execute("SELECT * FROM runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [run_summary(r) for r in rows]


def _stages(conn, run_id: int) -> list[dict]:
    latest: dict[str, dict] = {}
    for e in conn.execute("SELECT * FROM run_events WHERE run_id=? ORDER BY seq", (run_id,)):
        if e["type"] in ("completed", "skipped", "failed"):
            payload = loads(e["payload"]) or {}
            latest[e["stage"]] = {"status": e["status"], "summary": e["summary"], "ms": payload.get("ms"),
                                  "checks": payload.get("checks", [])}
    return [{"key": k, "title": t, **latest.get(k, {"status": None, "summary": "", "ms": None, "checks": []})}
            for k, t in STAGES]


def _extraction(conn, run_id: int) -> dict | None:
    ext = conn.execute("SELECT * FROM extractions WHERE run_id=?", (run_id,)).fetchone()
    if not ext:
        return None
    raw = json.loads(ext["raw"])
    ver = loads(ext["verification"]) or {}
    norm = loads(ext["normalized"]) or {}
    fields = []
    for key, label in FIELD_LABELS:
        v = ver.get(key, {})
        value = raw.get(key)
        if key == "bank_account_number":
            value = _mask(value)
        fields.append({"key": key, "label": label, "value": value, "status": v.get("status", "absent"),
                       "how": v.get("how"), "box": v.get("box")})
    line_ver = (ver.get("line_items") or {}).get("lines", [])
    norm_lines = norm.get("lines", [])
    lines = []
    for i, li in enumerate(raw.get("line_items", [])):
        n = norm_lines[i] if i < len(norm_lines) else {}
        lv = line_ver[i] if i < len(line_ver) else {}
        lines.append({"description": li.get("description"), "hsn": li.get("hsn_sac"), "qty": li.get("quantity"),
                      "unit_price": li.get("unit_price"), "amount": li.get("amount"),
                      "pre_tax_unit": n.get("unit_price"), "pre_tax_amount": n.get("amount"),
                      "period": n.get("period"), "status": lv.get("status"), "box": lv.get("box")})
    return {
        "read_path": ext["read_path"], "reader": ext["reader"], "pages": loads(ext["pages"]) or [],
        "doc_type": raw.get("doc_type"), "vendor_name": raw.get("vendor_name"),
        "tax_inclusive": raw.get("amounts_include_tax"), "fields": fields, "lines": lines,
        "totals": {k: norm.get(k) for k in ("subtotal", "cgst", "sgst", "igst", "tax_total", "total")},
        "notes": norm.get("notes", []),
    }


def _match_view(conn, decision_row) -> dict | None:
    m = loads(decision_row["match"]) if decision_row else None
    if not m or not m.get("po_no"):
        return {"po": None, "how": m.get("how") if m else None, "candidates": (m or {}).get("candidates", [])}
    po = master.po(conn, m["po_no"])
    lines = {l.line_no: l for l in po.lines}
    summary = {s["line_no"]: s for s in ledger.po_summary(conn, po)}
    view_lines = []
    for n, l in lines.items():
        s = summary[n]
        view_lines.append({"line_no": n, "description": l.description, "uom": l.uom, "ordered": str(l.qty),
                           "unit_price": str(l.unit_price), "consumed": str(s["consumed"]), "reserved": str(s["reserved"]),
                           "remaining": str(s["remaining"]), "received": str(s["received"]), "receipt": l.receipt})
    return {
        "po": po.po_no, "how": m["how"], "score": m.get("score"), "po_date": po.po_date, "po_type": po.po_type,
        "candidates": m.get("candidates", []), "pairs": m.get("pairs", []), "bundles": m.get("bundles", []),
        "unmatched": m.get("unmatched", []), "allocations": m.get("allocations", []), "lines": view_lines,
    }


def _actions_available(run: dict, decision: dict | None, match: dict | None) -> list[dict]:
    if not decision or run["status"] not in ("done", "error"):
        return []
    d = decision["decision"]
    if d in ("APPROVED", "REJECTED"):
        return []
    out = []
    if decision["primary_code"] == "PO-01":
        sugg = next((c["po_no"] for c in (match or {}).get("candidates", [])), None)
        for c in (match or {}).get("candidates", [])[:3]:
            out.append({"action": "confirm-po", "po": c["po_no"], "label": f"Confirm {c['po_no']}",
                        "primary": c["po_no"] == sugg, "score": c["score"]})
    elif d == "NEEDS_REVIEW":
        out.append({"action": "approve", "label": "Approve", "primary": True})
    else:
        out.append({"action": "approve", "label": "Release and approve", "primary": False, "needs_comment": True})
    out.append({"action": "reject", "label": "Reject", "primary": False, "needs_comment": d == "ON_HOLD"})
    return out


def run_detail(conn, run_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if not r:
        return None
    run = run_summary(r)
    d = conn.execute("SELECT * FROM decisions WHERE run_id=?", (run_id,)).fetchone()
    decision = None
    if d:
        rs = loads(d["reasons"]) or {}
        decision = {"decision": d["decision"], "primary_code": d["primary_code"], "headline": d["headline"],
                    "reasons": rs.get("reasons", []), "notes": rs.get("notes", []), "owner": d["owner"],
                    "next_action": d["next_action"], "release_condition": d["release_condition"],
                    "policy_version": d["policy_version"], "email": loads(d["email_draft"]),
                    "decided_by": d["decided_by"], "decided_at": d["decided_at"]}
    checks = [dict(c) | {"evidence": loads(c["evidence"])} for c in conn.execute(
        "SELECT stage, code, status, title, message, evidence FROM check_results WHERE run_id=? AND superseded=0 ORDER BY id",
        (run_id,))]
    match = _match_view(conn, d) if d else None
    events = [dict(e) | {"payload": None} for e in conn.execute(
        "SELECT seq, ts, stage, type, status, summary FROM run_events WHERE run_id=? ORDER BY seq", (run_id,))]
    actions = [dict(a) for a in conn.execute("SELECT * FROM human_actions WHERE run_id=? ORDER BY id", (run_id,))]
    expected = None
    stem = run["file"].rsplit(".", 1)[0]
    exp_path = DATA / "expected" / f"{stem}.json"
    if exp_path.exists():
        e = json.loads(exp_path.read_text())
        expected = {"scenario": e.get("scenario"), "decision": e["expected"]["decision"]}
    from app.policy import load_policy
    policy = load_policy()
    role = policy.required_role(decision["owner"]) if decision else None
    return {"run": run, "stages": _stages(conn, run_id), "decision": decision, "checks": checks,
            "extraction": _extraction(conn, run_id), "match": match, "events": events, "human_actions": actions,
            "available_actions": _actions_available(run, decision, match), "demo": expected,
            "who_can_act": {"role": role, "people": policy.people_with(role)} if role else None}


def demo_list(conn) -> list[dict]:
    manifest = json.loads((DATA / "manifest.json").read_text())
    out = []
    for item in manifest["corpus"]:
        exp = json.loads((DATA / "expected" / f"{item['id']}.json").read_text())
        name = item["file"].rsplit("/", 1)[-1]
        last = conn.execute("SELECT id, decision, status FROM runs WHERE file_name=? ORDER BY id DESC LIMIT 1",
                            (name,)).fetchone()
        out.append({"id": item["id"], "file": name, "scenario": exp["scenario"], "scan": exp.get("scan", False),
                    "expected": item["expected"]["decision"], "human": item.get("human"),
                    "last_run": dict(last) if last else None})
    return out


def _d(x) -> Decimal:
    return Decimal(x) if x not in (None, "") else Decimal(0)


def dashboard(conn) -> dict:
    runs = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE status IN ('done','error') ORDER BY id")]
    humans = {r["run_id"] for r in conn.execute("SELECT DISTINCT run_id FROM human_actions WHERE action != 'request-info'")}
    n = len(runs)
    touchless = [r for r in runs if r["decision"] == "APPROVED" and r["id"] not in humans]
    mix = {k: 0 for k in ("APPROVED", "NEEDS_REVIEW", "ON_HOLD", "REJECTED")}
    for r in runs:
        if r["decision"] in mix:
            mix[r["decision"]] += 1
    open_items = [r for r in runs if r["decision"] in ("NEEDS_REVIEW", "ON_HOLD")]
    stop_codes = {"DUP-01": "Duplicates", "DUP-02": "Duplicates", "DUP-03": "Duplicates", "PO-05": "Over-billing",
                  "SVC-02": "Duplicates", "RSK-01": "Bank-detail changes"}
    stopped = {}
    for r in runs:
        label = stop_codes.get(r["primary_code"] or "")
        if label and r["decision"] in ("REJECTED", "ON_HOLD") and r["total"] and r["primary_code"] != "DUP-01":
            s = stopped.setdefault(label, {"label": label, "count": 0, "value": Decimal(0)})
            s["count"] += 1
            s["value"] += _d(r["total"])
    titles = {c["code"]: c["title"] for c in conn.execute(
        "SELECT code, title FROM check_results WHERE status IN ('fail','warn') GROUP BY code")}
    reasons = {}
    for r in runs:
        if r["decision"] in ("NEEDS_REVIEW", "ON_HOLD", "REJECTED") and r["primary_code"]:
            code = r["primary_code"]
            x = reasons.setdefault(code, {"code": code, "title": REASON_LABELS.get(code, titles.get(code, code)),
                                          "count": 0, "value": Decimal(0), "decisions": {}})
            x["count"] += 1
            x["value"] += _d(r["total"])
            x["decisions"][r["decision"]] = x["decisions"].get(r["decision"], 0) + 1
    dec_rows = {d["run_id"]: dict(d) for d in conn.execute("SELECT run_id, owner, next_action, release_condition FROM decisions")}
    queue = [{**run_summary_row(r), "owner": dec_rows.get(r["id"], {}).get("owner"),
              "next_action": dec_rows.get(r["id"], {}).get("next_action")}
             for r in sorted(open_items, key=lambda r: r["started_at"])]
    durations = sorted(r["duration_ms"] for r in runs if r["duration_ms"] is not None and not r["is_seed"])
    median_ms = durations[len(durations) // 2] if durations else None
    ledger_view = []
    for po in master.all_pos(conn):
        rows = ledger.po_summary(conn, po)
        ordered = sum((x["ordered"] * x["unit_price"] for x in rows), Decimal(0))
        consumed = sum((x["consumed"] * x["unit_price"] for x in rows), Decimal(0))
        reserved = sum((x["reserved"] * x["unit_price"] for x in rows), Decimal(0))
        if consumed == 0 and reserved == 0:
            continue
        v = master.vendor(conn, po.vendor_id)
        ledger_view.append({"po": po.po_no, "vendor": v["legal_name"] if v else po.vendor_id, "type": po.po_type,
                            "ordered": str(ordered), "consumed": str(consumed), "reserved": str(reserved),
                            "lines": [{k: str(x[k]) if isinstance(x[k], Decimal) else x[k] for k in x} for x in rows]})
    ledger_view.sort(key=lambda p: p["po"], reverse=True)
    tokens = sum(r["llm_tokens"] or 0 for r in runs)
    return {
        "processed": n, "history": sum(1 for r in runs if r["is_seed"]), "touchless": len(touchless),
        "touchless_rate": round(len(touchless) / n, 3) if n else None,
        "mix": mix,
        "open": {"count": len(open_items), "value": str(sum((_d(r["total"]) for r in open_items), Decimal(0)))},
        "stopped": {"count": sum(s["count"] for s in stopped.values()),
                    "value": str(sum((s["value"] for s in stopped.values()), Decimal(0))),
                    "by": [{**s, "value": str(s["value"])} for s in stopped.values()]},
        "reasons": sorted([{**x, "value": str(x["value"])} for x in reasons.values()], key=lambda x: -x["count"]),
        "queue": queue, "median_ms": median_ms, "llm_tokens": tokens,
        "minutes_saved": len(touchless) * 10,
        "ledger": ledger_view,
        "payment_queue": [dict(q) for q in conn.execute("SELECT * FROM payment_queue ORDER BY id DESC LIMIT 50")],
    }


def run_summary_row(r: dict) -> dict:
    return {"id": r["id"], "file": r["file_name"], "vendor": r["vendor_name"], "total": r["total"],
            "decision": r["decision"], "primary_code": r["primary_code"], "headline": r["headline"],
            "age": _age(r["started_at"]), "is_seed": bool(r["is_seed"])}


def relpath(p) -> str:
    try:
        return str(p.relative_to(ROOT))
    except ValueError:
        return str(p)
