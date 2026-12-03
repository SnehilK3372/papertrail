"""PaperTrail command line.

    python -m app.cli reset                     # fresh DB + master data + seed history
    python -m app.cli run data/invoices/01_happy_apex.pdf
    python -m app.cli resolve 14 confirm-po --po PO-2026-1077 --by Meera
    python -m app.cli runs | show 14 | ledger PO-2026-1042 | queue

The live stage-by-stage output here is a terminal preview of the Day-5 live run view: both just
subscribe to the same event log.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from app.config import DATA, ROOT, load_env
from app.money import inr
from app.pipeline.context import STAGE_TITLES, STAGES
from app.pipeline.runner import process, resolve
from app.store import ledger, master
from app.store.db import connect, loads, reset
from app.store.events import subscribe

console = Console(highlight=False)
ICON = {"pass": "[green]✔[/]", "warn": "[yellow]▲[/]", "fail": "[red]✖[/]", "skip": "[dim]–[/]", None: "[dim]·[/]"}
DECISION_STYLE = {"APPROVED": "bold green", "NEEDS_REVIEW": "bold yellow", "ON_HOLD": "bold dark_orange",
                  "REJECTED": "bold red"}
STAGE_NO = {k: i for i, (k, _) in enumerate(STAGES, start=1)}


def _live_printer(event: dict) -> None:
    stage, typ = event["stage"], event["type"]
    if stage == "run" and typ == "started":
        console.rule(f"[bold]{event['summary']}")
    elif typ == "progress":
        console.print(f"      [dim]{event['summary']}[/]")
    elif typ in ("completed", "skipped", "failed") and stage in STAGE_TITLES:
        ms = (event.get("payload") or {}).get("ms")
        timing = f"[dim]{ms:>5} ms[/]" if ms is not None else "        "
        console.print(f"  {ICON[event['status']]} {STAGE_NO[stage]} {STAGE_TITLES[stage]:<18} {timing}  {event['summary']}")
        if typ == "completed" and stage not in ("decide", "act"):
            for c in (event.get("payload") or {}).get("checks", []):
                if c["status"] in ("warn", "fail"):
                    console.print(f"        {ICON[c['status']]} [dim]{c['code']}[/] {c['message']}")
    elif stage == "human":
        console.print(f"  [cyan]☺ {event['summary']}[/]")


def _decision_panel(result: dict) -> None:
    d = result["decision"]
    lines = [f"[{DECISION_STYLE[d]}]{d.replace('_', ' ')}[/]  {result['headline']}"]
    for r in result.get("reasons", [])[1:4]:
        lines.append(f"  also: [dim]{r['code']}[/] {r['text']}")
    for n in result.get("notes", []):
        lines.append(f"  [dim]note {n['code']}:[/] {n['text']}")
    if result.get("owner") and d != "APPROVED":
        lines.append(f"[bold]Owner:[/] {result['owner']}   [bold]Next:[/] {result['next_action']}")
    if result.get("release_condition"):
        lines.append(f"[bold]Release when:[/] {result['release_condition']}")
    if result.get("email"):
        e = result["email"]
        lines.append(f"[dim]✉ {e['kind']} draft → {e['to']}: “{e['subject']}”[/]")
    console.print(Panel("\n".join(lines), border_style=DECISION_STYLE[d].split()[-1], expand=False))


def cmd_reset(args) -> None:
    conn = connect()
    reset(conn)
    console.print("[bold]Database reset[/] · master data loaded from data/master")
    if args.no_seed:
        return
    manifest = json.loads((DATA / "manifest.json").read_text())
    table = Table("seed run", "file", "decision", "headline", box=None)
    for item in manifest["seed"]:
        r = process(ROOT / item["file"], conn=conn, reader=args.reader, source="seed", is_seed=True)
        table.add_row(str(r["run_id"]), Path(item["file"]).name, f"[{DECISION_STYLE[r['decision']]}]{r['decision']}[/]",
                      r["headline"][:70])
    console.print(table)


def cmd_run(args) -> None:
    conn = connect()
    unsubscribe = subscribe(_live_printer) if not args.quiet else (lambda: None)
    try:
        for f in args.files:
            result = process(f, conn=conn, reader=args.reader, actor=args.by)
            _decision_panel(result)
    finally:
        unsubscribe()


def cmd_resolve(args) -> None:
    conn = connect()
    if args.run_id == "latest":
        args.run_id = conn.execute("SELECT MAX(id) FROM runs").fetchone()[0]
    args.run_id = int(args.run_id)
    unsubscribe = subscribe(_live_printer)
    try:
        result = resolve(args.run_id, args.action, actor=args.by, po=args.po, comment=args.comment, conn=conn)
    finally:
        unsubscribe()
    if "reasons" not in result:
        result.update({"reasons": [], "notes": []})
    _decision_panel(result)


def cmd_runs(args) -> None:
    conn = connect()
    t = Table(box=None, pad_edge=False, expand=True)
    for name, kw in (("#", {"justify": "right", "min_width": 3}), ("file", {"max_width": 20}),
                     ("total", {"justify": "right", "min_width": 13}), ("PO", {"min_width": 5}),
                     ("decision", {"min_width": 12}), ("why", {"ratio": 1})):
        t.add_column(name, no_wrap=True, overflow="ellipsis", **kw)
    for r in conn.execute("SELECT * FROM runs ORDER BY id"):
        d = r["decision"] or "-"
        t.add_row(str(r["id"]) + ("[dim]s[/]" if r["is_seed"] else " "), Path(r["file_name"]).stem[:24],
                  inr(r["total"]) if r["total"] else "—", (r["po_no"] or "—").replace("PO-2026-", "…"),
                  f"[{DECISION_STYLE.get(d, '')}]{d}[/]", r["headline"] or "")
    console.print(t)
    console.print("[dim]s = seed history[/]")


def cmd_show(args) -> None:
    conn = connect()
    r = conn.execute("SELECT * FROM runs WHERE id=?", (args.run_id,)).fetchone()
    if not r:
        sys.exit(f"no run #{args.run_id}")
    d = conn.execute("SELECT * FROM decisions WHERE run_id=?", (args.run_id,)).fetchone()
    console.rule(f"Run #{r['id']} · {r['file_name']} · {r['read_path']} path · {r['reader']}")
    t = Table("stage", "code", "", "check", "detail", box=None)
    for c in conn.execute("SELECT * FROM check_results WHERE run_id=? AND superseded=0 ORDER BY id", (args.run_id,)):
        t.add_row(c["stage"], c["code"], ICON[c["status"]], c["title"], c["message"])
    console.print(t)
    if d:
        console.print(f"\n[{DECISION_STYLE[d['decision']]}]{d['decision']}[/] - {d['headline']}")
        console.print(f"Owner: {d['owner']} · Next: {d['next_action']} · policy {d['policy_version']} · by {d['decided_by']}")
        if d["email_draft"]:
            e = loads(d["email_draft"])
            console.print(Panel(e["body"], title=f"{e['kind']} draft → {e['to']} · {e['subject']}", expand=False))
    acts = conn.execute("SELECT * FROM human_actions WHERE run_id=? ORDER BY id", (args.run_id,)).fetchall()
    for a in acts:
        console.print(f"[cyan]{a['ts']} {a['actor']}: {a['action']} {a['detail'] or ''} {a['comment'] or ''}[/]")
    if args.events:
        for e in conn.execute("SELECT * FROM run_events WHERE run_id=? ORDER BY seq", (args.run_id,)):
            console.print(f"[dim]{e['seq']:>3} {e['ts'][11:23]} {e['stage']:<10} {e['type']:<9} {e['status'] or '':<5}[/] {e['summary']}")


def cmd_ledger(args) -> None:
    conn = connect()
    pos = [master.po(conn, args.po)] if args.po else master.all_pos(conn)
    for po in pos:
        rows = ledger.po_summary(conn, po)
        t = Table(f"{po.po_no} · {po.vendor_id} · {po.po_type}", "ordered", "billed (approved)", "reserved",
                  "remaining", "received", box=None)
        for x in rows:
            t.add_row(f"{x['line_no']}. {x['description'][:40]}", f"{x['ordered']:g}", f"{x['consumed']:g}",
                      f"{x['reserved']:g}", f"{x['remaining']:g}",
                      f"{x['received']:g}" if x["receipt"] == "grn" else f"[dim]{x['receipt']}[/]")
        console.print(t)


def cmd_queue(args) -> None:
    conn = connect()
    t = Table("run", "vendor", "invoice", "amount", "due", "pay to", box=None)
    for q in conn.execute("SELECT * FROM payment_queue ORDER BY id"):
        t.add_row(str(q["run_id"]), q["vendor_name"].replace(" Pvt. Ltd.", "").replace(" LLP", ""),
                  q["invoice_number"] or "—", inr(q["amount"]), q["due_date"] or "—",
                  f"…{q['bank_account_last4']} (master)")
    console.print(t)


def cmd_backup(args) -> None:
    """Consistent online copy of the database (safe while the server runs), next to it in backups/."""
    import sqlite3
    import time as _time

    from app.config import DB_PATH, VAR
    dest_dir = Path(args.to) if args.to else VAR / "backups"
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"papertrail-{_time.strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(DB_PATH)
    with sqlite3.connect(dest) as out:
        src.backup(out)
    src.close()
    console.print(f"backed up {DB_PATH} -> {dest}")


def main(argv=None) -> None:
    load_env()
    p = argparse.ArgumentParser(prog="papertrail", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("reset", help="fresh DB, master data and seed history")
    s.add_argument("--no-seed", action="store_true")
    s.add_argument("--reader", choices=["auto", "llm", "offline", "oracle"])
    s.set_defaults(fn=cmd_reset)
    s = sub.add_parser("run", help="process invoice PDF(s)")
    s.add_argument("files", nargs="+")
    s.add_argument("--reader", choices=["auto", "llm", "offline", "oracle"])
    s.add_argument("--by", default="system")
    s.add_argument("-q", "--quiet", action="store_true")
    s.set_defaults(fn=cmd_run)
    s = sub.add_parser("resolve", help="human action on a run")
    s.add_argument("run_id", help="run number, or 'latest'")
    s.add_argument("action", choices=["confirm-po", "approve", "reject", "request-info"])
    s.add_argument("--po")
    s.add_argument("--by", default="reviewer")
    s.add_argument("--comment")
    s.set_defaults(fn=cmd_resolve)
    sub.add_parser("runs", help="list runs").set_defaults(fn=cmd_runs)
    s = sub.add_parser("show", help="checks, decision, email draft for one run")
    s.add_argument("run_id", type=int)
    s.add_argument("--events", action="store_true")
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser("ledger", help="PO ledger")
    s.add_argument("po", nargs="?")
    s.set_defaults(fn=cmd_ledger)
    sub.add_parser("queue", help="payment queue").set_defaults(fn=cmd_queue)
    s = sub.add_parser("backup", help="copy the database to var/backups (safe while the server runs)")
    s.add_argument("--to", help="folder for the copy")
    s.set_defaults(fn=cmd_backup)
    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
