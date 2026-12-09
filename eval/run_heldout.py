"""Reading accuracy on held-out layouts: invoices from vendors and templates the reader never saw.

    python eval/run_heldout.py                 # built-in offline reader (+ the LLM reader if a key is set)
    python eval/run_heldout.py --reader llm    # one reader only

The demo eval (run_eval.py) scores 100% with the offline reader, but that reader's label lists were written
against those same four layouts. This script reads data/heldout/ (12 invoices, 4 new layouts, 4 of them phone
scans; made by generator/make_heldout.py) and scores every field the same way run_eval.py does.

It also splits every wrong field into two kinds, because they have different costs:
  * missed - the reader returned nothing. The pipeline sees the gap and sends the invoice to a person.
  * wrong  - the reader returned a value that isn't what the PDF prints. This is the dangerous kind.
Decisions are not scored here: these vendors have no POs or receipts in the master data.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "eval"))

from app.config import load_env  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.models import InvoiceExtraction  # noqa: E402
from app.pipeline.understand import normalize  # noqa: E402
from app.read import llm_reader, offline_reader  # noqa: E402
from app.read.source import load  # noqa: E402
from run_eval import field_scores  # noqa: E402

HELDOUT = ROOT / "data" / "heldout"
BASELINE = ("First run, before any reader change (commit 5ee1ccd): offline reader 167/234 fields (71%), "
            "59 missed, 8 wrong values.")


def raw_values(ex: InvoiceExtraction) -> dict:
    """What the reader actually returned for each scored header field (None = it returned nothing)."""
    period = ex.service_period or next((li.service_period for li in ex.line_items if li.service_period), None)
    return {
        "doc_type": ex.doc_type, "vendor_gstin": ex.vendor_gstin, "invoice_number": ex.invoice_number,
        "invoice_date": ex.invoice_date, "po_reference": ex.po_reference_raw, "tax_inclusive": ex.amounts_include_tax,
        "subtotal": ex.subtotal, "cgst": ex.cgst, "sgst": ex.sgst, "igst": ex.igst, "total": ex.total,
        "bank_account": ex.bank_account_number, "bank_ifsc": ex.bank_ifsc, "service_period": period,
        "line_count": len(ex.line_items) or None,
    }


def kind_of_miss(field: str, ex: InvoiceExtraction, raw: dict) -> str:
    if field.startswith("line") and "." in field:          # line3.amount
        idx, attr = field[4:].split(".")
        i = int(idx) - 1
        got = ex.line_items[i] if i < len(ex.line_items) else None
        return "missed" if got is None or getattr(got, attr) is None else "wrong"
    return "missed" if raw.get(field) in (None, "") else "wrong"


def evaluate(reader: str, manifest: dict) -> dict:
    client = LLMClient() if reader == "llm" else None
    rows = []
    t0 = time.monotonic()
    for item in manifest["invoices"]:
        rec = json.loads((HELDOUT / "expected" / f"{item['id']}.json").read_text())
        src = load(ROOT / item["file"])
        start = time.monotonic()
        if reader == "llm":
            ex, _ = llm_reader.read(src, client, manifest["buyer_name"], manifest["buyer_gstin"])
        else:
            ex = offline_reader.read(src, manifest["buyer_gstin"])
        ms = int((time.monotonic() - start) * 1000)
        header, lines = field_scores(ex, asdict(normalize(ex, None, None)), rec["truth"])
        raw = raw_values(ex)
        wrong = [k for k, v in header.items() if not v] + [k for k, v in lines if not v]
        rows.append({"id": item["id"], "layout": item["layout"], "scan": item["scan"], "ms": ms,
                     "header": header, "lines": lines, "wrong": wrong,
                     "kinds": {k: kind_of_miss(k, ex, raw) for k in wrong}})
    return {"reader": reader, "rows": rows, "seconds": round(time.monotonic() - t0, 1)}


def _pct(ok: int, n: int) -> str:
    return f"{ok}/{n} ({ok / n:.0%})" if n else "-"


def summarise(res: dict) -> dict:
    rows = res["rows"]
    n = sum(len(r["header"]) + len(r["lines"]) for r in rows)
    bad = sum(len(r["wrong"]) for r in rows)
    missed = sum(1 for r in rows for k in r["kinds"].values() if k == "missed")
    return {"ok": n - bad, "n": n, "missed": missed, "wrong": bad - missed}


def render(results: list[dict], manifest: dict) -> str:
    n_inv = len(manifest["invoices"])
    n_scan = sum(1 for i in manifest["invoices"] if i["scan"])
    layouts = sorted({i["layout"] for i in manifest["invoices"]})
    out = ["# Held-out evaluation: unseen invoice layouts", "",
           f"{n_inv} invoices from 4 fictional vendors in {len(layouts)} layouts that the built-in reader was not "
           f"developed against ({', '.join(layouts)}); {n_scan} are phone scans. They use wording such as "
           "\"Invoice #\", \"Ref:\", \"Dt.\", \"Document No.\" (label above the value), \"P.O.#\", the PO quoted "
           "inside a sentence, \"Net Payable\" and \"Amount due\". Made by `generator/make_heldout.py`; scored by "
           "`eval/run_heldout.py` with the same field rules as `eval/report.md`.", "",
           "A wrong field is either **missed** (the reader returned nothing, so the invoice goes to a person) or "
           "**wrong** (the reader returned a value the PDF doesn't print).", "",
           "| Reader | Field accuracy | Missed | Wrong value | Time |", "|---|---|---|---|---|"]
    for r in results:
        s = summarise(r)
        out.append(f"| {r['reader']} | **{_pct(s['ok'], s['n'])}** | {s['missed']} | {s['wrong']} | {r['seconds']} s |")
    out += ["", "For comparison, the offline reader scores 390/390 (100%) on the four layouts it was built for "
                "(`eval/report.md`).", "",
            f"**History.** {BASELINE} Since then, one reader change was prompted by this set: an IFSC is now taken "
            "from a line labelled \"IFSC\" / \"IFS Code\" first, because the bare pattern also matched the word "
            "PHOTOGRAPHY in a line item. Numbers above include that fix, so they are no longer a fully clean "
            "held-out measurement. The next reader change made because of this set needs a fresh held-out set."]
    for r in results:
        rows = r["rows"]
        out += ["", f"## Reader: {r['reader']}", "", "### By layout", "",
                "| Layout | Invoices | Field accuracy |", "|---|---|---|"]
        for lay in layouts:
            rs = [x for x in rows if x["layout"] == lay]
            n = sum(len(x["header"]) + len(x["lines"]) for x in rs)
            out.append(f"| {lay} | {len(rs)} | {_pct(n - sum(len(x['wrong']) for x in rs), n)} |")
        for label, cond in (("digital", False), ("scan", True)):
            rs = [x for x in rows if x["scan"] == cond]
            n = sum(len(x["header"]) + len(x["lines"]) for x in rs)
            out.append(f"| *all {label}* | {len(rs)} | {_pct(n - sum(len(x['wrong']) for x in rs), n)} |")
        out += ["", "### By field", "", "| Field | Correct | Missed | Wrong value |", "|---|---|---|---|"]
        fields = list(rows[0]["header"].keys())
        for f in fields:
            ok = sum(x["header"][f] for x in rows)
            missed = sum(1 for x in rows if x["kinds"].get(f) == "missed")
            out.append(f"| {f} | {_pct(ok, len(rows))} | {missed} | {len(rows) - ok - missed} |")
        cells = defaultdict(lambda: [0, 0, 0])
        for x in rows:
            for k, v in x["lines"]:
                attr = k.split(".")[1]
                cells[attr][0] += v
                cells[attr][1] += 1
                cells[attr][2] += x["kinds"].get(k) == "missed"
        for attr, (ok, n, missed) in cells.items():
            out.append(f"| line {attr} | {_pct(ok, n)} | {missed} | {n - ok - missed} |")
        out += ["", "### By invoice", "", "| Invoice | Layout | Path | Fields | Missed | Wrong value |",
                "|---|---|---|---|---|---|"]
        for x in rows:
            n = len(x["header"]) + len(x["lines"])
            missed = [k for k, v in x["kinds"].items() if v == "missed"]
            wrong = [k for k, v in x["kinds"].items() if v == "wrong"]
            out.append(f"| {x['id']} | {x['layout']} | {'scan' if x['scan'] else 'digital'} | {n - len(x['wrong'])}/{n} | "
                       f"{', '.join(missed) or '-'} | {', '.join(wrong) or '-'} |")
    return "\n".join(out) + "\n"


def main():
    load_env()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reader", choices=["offline", "llm"], help="default: offline, plus llm if a key is configured")
    p.add_argument("--out", default=str(ROOT / "eval" / "heldout_report.md"))
    args = p.parse_args()
    manifest = json.loads((HELDOUT / "manifest.json").read_text())
    readers = [args.reader] if args.reader else ["offline"] + (["llm"] if LLMClient().providers else [])
    results = []
    for reader in readers:
        res = evaluate(reader, manifest)
        results.append(res)
        s = summarise(res)
        print(f"{reader:8} fields {s['ok']}/{s['n']} ({s['ok'] / s['n']:.1%})   missed {s['missed']}   "
              f"wrong value {s['wrong']}   {res['seconds']} s")
        for x in res["rows"]:
            n = len(x["header"]) + len(x["lines"])
            extra = "  " + ", ".join(f"{k}({v[0]})" for k, v in x["kinds"].items()) if x["wrong"] else ""
            print(f"   {x['id']:28} {n - len(x['wrong']):>2}/{n}{extra}")
    out = Path(args.out).resolve()
    out.write_text(render(results, manifest))
    print(f"report → {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}")


if __name__ == "__main__":
    main()
