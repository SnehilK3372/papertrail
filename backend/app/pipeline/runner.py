"""Run an invoice through the 8 stages, and apply human actions afterwards.

Every stage emits started/completed events into the append-only log; the CLI (and the Day-5 live run
view) just subscribe to that log. If anything throws, the run FAILS CLOSED: it goes to a human, never
to payment.
"""
from __future__ import annotations

import time
import traceback
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from app.models import InvoiceExtraction
from app.pipeline import act, decide, match, risk, understand, validate
from app.pipeline.context import Check, RunContext
from app.pipeline.stage_read import intake, read
from app.policy import Policy, load_policy
from app.store import ledger
from app.store.db import connect, dumps, loads
from app.store.events import EventLog

STAGE_FUNCS = [
    ("intake", lambda ctx: (intake(ctx), ctx.checks[-1].message)[1]),
    ("read", lambda ctx: _read_summary(ctx, read(ctx))),
    ("understand", understand.run),
    ("validate", validate.run),
    ("match", match.run),
    ("risk", risk.run),
    ("decide", decide.run),
    ("act", act.run),
]


def reader_label(reader: str | None) -> str:
    """'llm:anthropic/claude-… (cached)' -> 'AI reader (Claude, cached)'; 'offline' -> 'Built-in reader …'."""
    reader = reader or ""
    if reader.startswith("llm:"):
        provider = reader[4:].split("/", 1)[0]
        name = {"anthropic": "Claude", "gemini": "Gemini"}.get(provider, provider)
        return f"AI reader ({name}{', cached read' if '(cached)' in reader else ''})"
    if reader.startswith("oracle"):
        return "Ground-truth reader (test mode)"
    return "Built-in reader (layout rules + OCR, no AI)"


def _read_summary(ctx: RunContext, _=None) -> str:
    v = ctx.verification
    fields = [k for k, x in v.items() if k != "line_items" and x.get("status") in ("verified", "unverified")]
    ok = sum(1 for k in fields if v[k]["status"] == "verified")
    li = v.get("line_items", {})
    return (f"{reader_label(ctx.reader)} · {ok}/{len(fields)} fields checked against the page"
            f" · {li.get('verified', 0)}/{li.get('count', 0)} lines")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _run_stage(ctx: RunContext, key: str, fn) -> None:
    ctx.events.emit(key, "started")
    t0 = time.monotonic()
    summary = fn(ctx) or ""
    checks = ctx.stage_checks(key)
    status = ("fail" if any(c.status == "fail" for c in checks) else
              "warn" if any(c.status == "warn" for c in checks) else
              "skip" if checks and all(c.status == "skip" for c in checks) else "pass")
    if key == "decide":
        status = {"APPROVED": "pass", "NEEDS_REVIEW": "warn"}.get(ctx.decision["decision"], "fail")
    for c in checks:
        ctx.conn.execute(
            "INSERT INTO check_results (run_id, stage, code, status, title, message, evidence) VALUES (?,?,?,?,?,?,?)",
            (ctx.run_id, c.stage, c.code, c.status, c.title, c.message, dumps(c.evidence) if c.evidence else None))
    ctx.events.emit(key, "completed", status, summary, {
        "ms": int((time.monotonic() - t0) * 1000),
        "checks": [{"code": c.code, "status": c.status, "title": c.title, "message": c.message} for c in checks]})


def _finish(ctx: RunContext, started: float, status: str = "done", keep_duration: bool = False) -> dict:
    d = ctx.decision
    ctx.conn.execute(
        "UPDATE runs SET status=?, decision=?, primary_code=?, headline=? WHERE id=?",
        (status, d.get("decision"), d.get("primary_code"), d.get("headline"), ctx.run_id))
    if not keep_duration:
        ctx.conn.execute("UPDATE runs SET finished_at=?, duration_ms=? WHERE id=?",
                         (_now(), int((time.monotonic() - started) * 1000), ctx.run_id))
    return {"run_id": ctx.run_id, **d, "po": ctx.match.po.po_no if ctx.match and ctx.match.po else None}


def _fail_closed(ctx: RunContext, stage: str, exc: Exception) -> None:
    ctx.events.emit(stage, "failed", "fail", f"{type(exc).__name__}: {exc}",
                    {"trace": traceback.format_exc()[-2000:]})
    ctx.add(Check("SYS-01", stage, "fail", "Processing error",
                  f"The {stage} stage failed ({type(exc).__name__}: {str(exc)[:160]}). Routed to a human - "
                  f"an error never leads to payment."))
    ctx.match.allocations = []
    ctx.decision = decide.decide(ctx.checks, ctx.policy)
    act.run(ctx)


def create_run(conn, path: str | Path, source: str = "upload", is_seed: bool = False, display_name: str | None = None) -> int:
    """Register a run before processing (status 'queued'), so a UI can open its live view immediately."""
    path = Path(path)
    cur = conn.execute("INSERT INTO runs (file_name, file_path, source, is_seed, status, started_at) VALUES (?,?,?,?,?,?)",
                       (display_name or path.name, str(path), source, int(is_seed), "queued", _now()))
    return cur.lastrowid


def process(path: str | Path, conn=None, policy: Policy | None = None, reader: str | None = None,
            source: str = "upload", is_seed: bool = False, actor: str = "system", run_id: int | None = None) -> dict:
    conn = conn or connect()
    policy = policy or load_policy()
    path = Path(path)
    if run_id is None:
        run_id = create_run(conn, path, source, is_seed)
    conn.execute("UPDATE runs SET status='running', started_at=? WHERE id=?", (_now(), run_id))
    ctx = RunContext(conn=conn, run_id=run_id, path=path, policy=policy, events=EventLog(conn, run_id),
                     options={"reader": reader, "actor": actor})
    started = time.monotonic()
    name = conn.execute("SELECT file_name FROM runs WHERE id=?", (run_id,)).fetchone()["file_name"]
    ctx.events.emit("run", "started", None, f"Run #{run_id}: {name}")
    stage = "intake"
    try:
        for stage, fn in STAGE_FUNCS:
            if ctx.halted and stage in ("read", "understand", "validate", "match", "risk"):
                ctx.events.emit(stage, "skipped", "skip", "Skipped - exact duplicate file")
                continue
            _run_stage(ctx, stage, fn)
        result = _finish(ctx, started)
    except Exception as exc:  # fail closed
        _fail_closed(ctx, stage, exc)
        result = _finish(ctx, started, status="error")
    ctx.events.emit("run", "completed", None, f"{result['decision']}: {result['headline']}")
    result["email"] = ctx.decision.get("email")
    return result


# ---------------------------------------------------------------- human actions

def _rebuild(conn, run_id: int, policy: Policy, options: dict) -> RunContext:
    run = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    ext = conn.execute("SELECT * FROM extractions WHERE run_id=?", (run_id,)).fetchone()
    if run is None or ext is None:
        raise ValueError(f"run #{run_id} has no stored extraction")
    ctx = RunContext(conn=conn, run_id=run_id, path=Path(run["file_path"]), policy=policy,
                     events=EventLog(conn, run_id), options=options, sha256=run["file_sha256"],
                     read_path=ext["read_path"], reader=ext["reader"],
                     extraction=InvoiceExtraction.model_validate_json(ext["raw"]),
                     verification=loads(ext["verification"]) or {})
    for r in conn.execute("SELECT * FROM check_results WHERE run_id=? AND stage IN ('intake') AND superseded=0",
                          (run_id,)):
        ctx.checks.append(Check(r["code"], r["stage"], r["status"], r["title"], r["message"], loads(r["evidence"]) or {}))
    return ctx


def resolve(run_id: int, action: str, actor: str = "reviewer", po: str | None = None, comment: str | None = None,
            conn=None, policy: Policy | None = None) -> dict:
    """Human actions: confirm-po <PO> | approve | reject | request-info. All are logged to the audit trail."""
    conn = conn or connect()
    policy = policy or load_policy()
    run = conn.execute("SELECT * FROM runs WHERE id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError(f"no run #{run_id}")
    if run["decision"] in ("APPROVED", "REJECTED") and action != "request-info":
        raise ValueError(f"run #{run_id} is already {run['decision']}")
    conn.execute("INSERT INTO human_actions (run_id, actor, action, detail, comment, ts) VALUES (?,?,?,?,?,?)",
                 (run_id, actor, action, po, comment, _now()))
    events = EventLog(conn, run_id)
    events.emit("human", "action", None, f"{actor}: {action}" + (f" {po}" if po else "") +
                (f" - “{comment}”" if comment else ""))
    started = time.monotonic()

    if action == "confirm-po":
        if not po:
            raise ValueError("confirm-po needs a PO number")
        ctx = _rebuild(conn, run_id, policy, {"confirmed_po": po, "actor": actor})
        conn.execute("UPDATE check_results SET superseded=1 WHERE run_id=? AND stage != 'intake' AND stage != 'read'",
                     (run_id,))
        for stage, fn in STAGE_FUNCS[2:]:
            _run_stage(ctx, stage, fn)
        result = _finish(ctx, started, keep_duration=True)
        result["email"] = ctx.decision.get("email")
        return result

    if action in ("approve", "reject"):
        decision = "APPROVED" if action == "approve" else "REJECTED"
        headline = f"{decision.title().replace('_', ' ')} by {actor}" + (f": {comment}" if comment else "")
        if action == "approve":
            ledger.transition(conn, run_id, "consumed")
            v = conn.execute("SELECT * FROM vendors WHERE vendor_id=?", (run["vendor_id"],)).fetchone()
            due = None
            if run["invoice_date"] and v and v["payment_terms_days"] is not None:
                due = (date.fromisoformat(run["invoice_date"]) + timedelta(days=int(v["payment_terms_days"]))).isoformat()
            conn.execute(
                "INSERT INTO payment_queue (run_id, vendor_id, vendor_name, invoice_number, amount, due_date, "
                "bank_account_last4, queued_at) VALUES (?,?,?,?,?,?,?,?)",
                (run_id, run["vendor_id"], run["vendor_name"], run["invoice_number"], run["total"], due,
                 v["bank_account"][-4:] if v else None, _now()))
        else:
            ledger.transition(conn, run_id, "released")
        # The person's call replaces the routing too: an approval goes to the payment run, a rejection to nobody.
        owner, next_action = (("Payment run", "Queued for payment") if action == "approve"
                              else ("AP team → vendor", "Do not pay. Tell the vendor why the invoice was rejected"))
        conn.execute("UPDATE decisions SET decision=?, headline=?, decided_by=?, decided_at=?, owner=?, next_action=?, "
                     "release_condition=NULL WHERE run_id=?",
                     (decision, headline, actor, _now(), owner, next_action, run_id))
        conn.execute("UPDATE runs SET decision=?, headline=? WHERE id=?", (decision, headline, run_id))
        events.emit("decide", "completed", "pass" if decision == "APPROVED" else "fail", f"{decision} - {headline}")
        return {"run_id": run_id, "decision": decision, "headline": headline}

    if action == "request-info":
        return {"run_id": run_id, "decision": run["decision"], "headline": run["headline"]}
    raise ValueError(f"unknown action {action!r}")
