"""Policy what-if: "what would have happened under a different policy?"

Replays the whole history, in the original order, on an in-memory copy of the database:
  * the stored reading of each invoice is reused (no PDF re-reading, no LLM calls), so it takes milliseconds
  * every stage from Understand onwards re-runs under the candidate policy, so the PO ledger,
    duplicate checks and tolerances all behave exactly as they would have
  * the human actions that were taken are replayed too; if the new policy makes one unnecessary
    (e.g. an inferred PO is now trusted automatically), that is reported
The real database is never touched, and replay events are never broadcast to live views.
"""
from __future__ import annotations

import re
import sqlite3
import time
from collections import defaultdict
from pathlib import Path

import yaml

from app.models import InvoiceExtraction
from app.pipeline import runner
from app.pipeline.context import RunContext
from app.pipeline.stage_read import intake
from app.policy import Policy, load_policy
from app.store.db import TABLES_RUNTIME, loads
from app.store.events import EventLog, muted

EDITABLE = {
    "tolerances.price_variance.auto_pct": ("Auto-approve price variance up to (%)", float),
    "tolerances.price_variance.auto_abs_inr": ("…and up to (₹ per line)", float),
    "tolerances.price_variance.review_pct": ("Send to review up to (%), hold above", float),
    "matching.inferred_po": ("Inferred POs", str),
    "approvals.auto_approve_limit_inr": ("Manager approval above (₹)", float),
    "duplicates.lookalike_amount_pct": ("Lookalike if amount within (%)", float),
    "duplicates.goods_window_days": ("Lookalike window for goods (days)", int),
}


def get_dotted(raw: dict, key: str):
    node = raw
    for part in key.split("."):
        node = node[part]
    return node


def with_changes(changes: dict, base: Policy | None = None) -> Policy:
    policy = base or load_policy()
    raw = yaml.safe_load(yaml.safe_dump(policy.raw))  # deep copy
    for key, value in changes.items():
        if key not in EDITABLE:
            raise ValueError(f"{key} is not an editable policy setting")
        cast = EDITABLE[key][1]
        node = raw
        parts = key.split(".")
        for part in parts[:-1]:
            node = node[part]
        node[parts[-1]] = cast(value)
    raw["policy_version"] = f"{policy.version}+what-if"
    return Policy(raw=raw, path=policy.path)


def _clone(conn: sqlite3.Connection) -> sqlite3.Connection:
    mem = sqlite3.connect(":memory:", isolation_level=None, check_same_thread=False)
    conn.backup(mem)
    mem.row_factory = sqlite3.Row
    return mem


def simulate(conn: sqlite3.Connection, policy: Policy) -> dict:
    t0 = time.monotonic()
    original = [dict(r) for r in conn.execute("SELECT * FROM runs WHERE status IN ('done','error') ORDER BY id")]
    exts = {r["run_id"]: dict(r) for r in conn.execute("SELECT * FROM extractions")}
    actions = defaultdict(list)
    for a in conn.execute("SELECT * FROM human_actions ORDER BY id"):
        actions[a["run_id"]].append(dict(a))

    mem = _clone(conn)
    for table in TABLES_RUNTIME:
        mem.execute(f"DELETE FROM {table}")
    rows = []
    with muted():
        for run in original:
            mem.execute("INSERT INTO runs (id, file_name, file_path, file_sha256, source, is_seed, status, started_at) "
                        "VALUES (?,?,?,?,?,?,?,?)", (run["id"], run["file_name"], run["file_path"], run["file_sha256"],
                                                     run["source"], run["is_seed"], "running", run["started_at"]))
            ext = exts.get(run["id"])
            ctx = RunContext(conn=mem, run_id=run["id"], path=Path(run["file_path"]), policy=policy,
                             events=EventLog(mem, run["id"]), options={"actor": "simulation"},
                             sha256=run["file_sha256"])
            started = time.monotonic()
            try:
                runner._run_stage(ctx, "intake", lambda c: (intake(c), c.checks[-1].message)[1])
                if not ctx.halted:
                    if ext is None:
                        raise RuntimeError("no stored reading for this run")
                    ctx.read_path, ctx.reader = ext["read_path"], ext["reader"]
                    ctx.extraction = InvoiceExtraction.model_validate_json(ext["raw"])
                    ctx.verification = loads(ext["verification"]) or {}
                    mem.execute("INSERT INTO extractions (run_id, raw, verification, read_path, reader, pages) "
                                "VALUES (?,?,?,?,?,?)", (run["id"], ext["raw"], ext["verification"], ext["read_path"],
                                                        ext["reader"], ext.get("pages")))
                    stages = runner.STAGE_FUNCS[2:]
                else:
                    stages = runner.STAGE_FUNCS[6:]
                for key, fn in stages:
                    runner._run_stage(ctx, key, fn)
                runner._finish(ctx, started)
            except Exception as exc:  # same fail-closed rule as live runs
                runner._fail_closed(ctx, "replay", exc)
                runner._finish(ctx, started, status="error")
            human_notes = []
            for a in actions.get(run["id"], []):
                if a["action"] == "request-info":
                    continue
                try:
                    runner.resolve(run["id"], a["action"], actor=a["actor"], po=a["detail"], comment=a["comment"],
                                   conn=mem, policy=policy)
                    human_notes.append(f"{a['actor']}: {a['action']}" + (f" {a['detail']}" if a["detail"] else ""))
                except ValueError:
                    human_notes.append(f"{a['actor']}'s {a['action']} no longer needed")
            after = mem.execute("SELECT decision, primary_code, headline FROM runs WHERE id=?", (run["id"],)).fetchone()
            rows.append({
                "run_id": run["id"], "file": run["file_name"], "vendor": run["vendor_name"], "total": run["total"],
                "is_seed": bool(run["is_seed"]),
                "before": run["decision"], "before_code": run["primary_code"], "before_headline": run["headline"],
                "after": after["decision"], "after_code": after["primary_code"], "after_headline": after["headline"],
                "changed": run["decision"] != after["decision"] or run["primary_code"] != after["primary_code"],
                "human": human_notes,
                "human_before": bool([a for a in actions.get(run["id"], []) if a["action"] != "request-info"]),
                "human_after": any("no longer" not in h for h in human_notes),
            })
    mem.close()

    def tally(key):
        out = defaultdict(int)
        for r in rows:
            out[r[key] or "NONE"] += 1
        return dict(out)

    def touchless(when):
        auto = [r for r in rows if r[when] == "APPROVED" and not r[f"human_{when}"]]
        return round(len(auto) / len(rows), 3) if rows else 0.0

    return {
        "policy_version": policy.version, "runs": len(rows), "changed": sum(r["changed"] for r in rows),
        "before": tally("before"), "after": tally("after"),
        "touchless_before": touchless("before"), "touchless_after": touchless("after"),
        "rows": rows, "ms": int((time.monotonic() - t0) * 1000),
    }


def apply_to_file(changes: dict, path: Path | None = None) -> str:
    """Write changes into policy.yaml, keeping its comments, and bump policy_version. Returns the new version.
    With no path, edits go to the copy in the data folder (created from the shipped file on first save)."""
    if path is None:
        import shutil

        from app import policy as pol
        from app.config import POLICY_PATH
        if not pol.ACTIVE_POLICY_PATH.exists():
            pol.ACTIVE_POLICY_PATH.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(POLICY_PATH, pol.ACTIVE_POLICY_PATH)
        path = pol.ACTIVE_POLICY_PATH
    policy = load_policy(path)
    path = policy.path
    text = path.read_text()
    for key, value in changes.items():
        if key not in EDITABLE:
            raise ValueError(f"{key} is not an editable policy setting")
        leaf = key.split(".")[-1]
        pattern = re.compile(rf"^(\s*{re.escape(leaf)}:\s*)([^#\n]*?)(\s*(#.*)?)$", re.M)
        if len(pattern.findall(text)) != 1:
            raise ValueError(f"can't find a unique '{leaf}' line in {path.name}")
        cast = EDITABLE[key][1]
        val = cast(value)
        shown = (f"{val:g}" if isinstance(val, float) else str(val))
        text = pattern.sub(lambda m: f"{m.group(1)}{shown}{m.group(3)}", text)
    old = policy.version
    m = re.match(r"^(.*?)(\d+)$", old)
    new = f"{m.group(1)}{int(m.group(2)) + 1}" if m else f"{old}-1"
    text = re.sub(r"^policy_version:.*$", f"policy_version: {new}", text, count=1, flags=re.M)
    path.write_text(text)
    return new
