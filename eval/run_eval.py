"""Evaluate PaperTrail against the labelled corpus.

    python eval/run_eval.py                    # reader = auto (LLM if a key is set, else the built-in offline reader)
    python eval/run_eval.py --reader oracle    # decision logic alone, given perfect reading
    python eval/run_eval.py --all              # offline + oracle (+ llm if configured) -> eval/report.md

For each reader it replays the full history from a clean database (seed invoices, then the 12 demo
invoices in order, applying the human step for #07) and measures:
  * field accuracy    - each extracted field vs the ground truth printed on the PDF
  * line accuracy     - quantity, unit price and amount of every line
  * decision accuracy - decision AND primary reason code AND matched PO, vs what the scenario expects
Uses its own database (var/eval/), so it never touches the demo database.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import DATA, load_env  # noqa: E402
from app.llm.client import LLMClient  # noqa: E402
from app.models import InvoiceExtraction  # noqa: E402
from app.pipeline.runner import process, resolve  # noqa: E402
from app.rules.dates import parse_date, parse_period  # noqa: E402
from app.rules.gstin import normalize_ifsc  # noqa: E402
from app.rules.invoice_no import canonical, po_digits  # noqa: E402
from app.store.db import connect, loads, reset  # noqa: E402


def _d(x):
    return None if x in (None, "") else Decimal(str(x))


def _zero_none(x):
    x = _d(x)
    return None if x is None or x == 0 else x


def field_scores(ex: InvoiceExtraction, norm: dict, truth: dict) -> tuple[dict, list[tuple[str, bool]]]:
    """Return per-field correctness for header fields and lines."""
    def same_po(a, b):
        return (po_digits(a) or None) == (po_digits(b) or None)

    header = {
        "doc_type": ex.doc_type == truth["doc_type"],
        "vendor_gstin": ex.vendor_gstin == truth["vendor_gstin"],
        "invoice_number": canonical(ex.invoice_number) == canonical(truth["invoice_number"]),
        "invoice_date": parse_date(ex.invoice_date) == parse_date(truth["invoice_date"]),
        "po_reference": same_po(ex.po_reference_raw, truth["po_reference_raw"]),
        "tax_inclusive": ex.amounts_include_tax == truth["amounts_include_tax"],
        "subtotal": _d(norm["subtotal"]) == _d(truth["subtotal"]),
        "cgst": _zero_none(ex.cgst) == _zero_none(truth["cgst"]),
        "sgst": _zero_none(ex.sgst) == _zero_none(truth["sgst"]),
        "igst": _zero_none(ex.igst) == _zero_none(truth["igst"]),
        "total": _d(ex.total) == _d(truth["total"]),
        "bank_account": ex.bank_account_number == truth["bank_account_number"],
        "bank_ifsc": normalize_ifsc(ex.bank_ifsc) == truth["bank_ifsc"],
        "service_period": parse_period(ex.service_period or next(
            (li.service_period for li in ex.line_items if li.service_period), None)) == parse_period(truth["service_period"]),
        "line_count": len(ex.line_items) == len(truth["line_items"]),
    }
    lines = []
    for i, t in enumerate(truth["line_items"]):
        got = ex.line_items[i] if i < len(ex.line_items) else None
        for k in ("quantity", "unit_price", "amount"):
            lines.append((f"line{i + 1}.{k}", got is not None and _d(getattr(got, k)) == _d(t[k])))
    return header, lines


def evaluate(reader: str, var_dir: Path) -> dict:
    os.environ["PAPERTRAIL_VAR"] = str(var_dir)
    conn = connect(var_dir / "eval.db")
    reset(conn)
    manifest = json.loads((DATA / "manifest.json").read_text())
    rows = []
    t0 = time.monotonic()
    for group in ("seed", "corpus"):
        for item in manifest[group]:
            exp_rec = json.loads((DATA / "expected" / f"{item['id']}.json").read_text())
            start = time.monotonic()
            result = process(ROOT / item["file"], conn=conn, reader=reader, source=f"eval-{group}",
                             is_seed=group == "seed")
            ms = int((time.monotonic() - start) * 1000)
            run_id = result["run_id"]
            ext = conn.execute("SELECT * FROM extractions WHERE run_id=?", (run_id,)).fetchone()
            ex = InvoiceExtraction.model_validate_json(ext["raw"])
            header, lines = field_scores(ex, loads(ext["normalized"]), exp_rec["truth"])
            expected = item["expected"]
            ok = (result["decision"] == expected["decision"]
                  and (expected.get("primary") is None or result["primary_code"] == expected["primary"])
                  and (expected.get("po") is None or result.get("po") == expected["po"]))
            after = None
            human = item.get("human")
            if human:
                r2 = resolve(run_id, human["action"], actor="eval", po=human.get("po"), conn=conn)
                after = r2["decision"]
                ok = ok and after == human["then"]
            rows.append({
                "id": item["id"], "group": group, "scenario": exp_rec["scenario"], "path": ext["read_path"],
                "reader": ext["reader"], "ms": ms, "header": header, "lines": lines,
                "expected": expected["decision"] + (f" ({expected['primary']})" if expected.get("primary") else ""),
                "got": result["decision"] + (f" ({result['primary_code']})" if result.get("primary_code") else ""),
                "after": after, "expected_after": human["then"] if human else None, "ok": ok,
                "wrong_fields": [k for k, v in header.items() if not v] + [k for k, v in lines if not v],
            })
    conn.close()
    n_fields = sum(len(r["header"]) + len(r["lines"]) for r in rows)
    ok_fields = sum(sum(r["header"].values()) + sum(v for _, v in r["lines"]) for r in rows)
    return {
        "reader": reader, "rows": rows, "seconds": round(time.monotonic() - t0, 1),
        "fields": (ok_fields, n_fields),
        "decisions": (sum(r["ok"] for r in rows), len(rows)),
        "corpus_decisions": (sum(r["ok"] for r in rows if r["group"] == "corpus"),
                             sum(1 for r in rows if r["group"] == "corpus")),
    }


def render(results: list[dict]) -> str:
    out = ["# PaperTrail evaluation", "",
           "Each reader replays the full history from a clean database: 8 seed invoices, then the 12 demo invoices "
           "in order (with the human confirm on #07). Ground truth comes from the generator, so every label is exact.",
           "",
           "*Fields* counts every header field plus every cell of every line item (description, quantity, unit price, "
           "amount...), so one invoice contributes 18 to 24. The app's routing slip reports header fields and lines "
           "separately (for example 10/10 fields and 3/3 lines). Readers: *offline* is the built-in reader (layout rules "
           "+ OCR, no AI); *oracle* reads the ground truth, to test the decision logic alone; *llm* runs when a key is set.",
           "", "| Reader | Field accuracy | Demo decisions | All decisions (incl. seed) | Time |", "|---|---|---|---|---|"]
    for r in results:
        f_ok, f_n = r["fields"]
        c_ok, c_n = r["corpus_decisions"]
        d_ok, d_n = r["decisions"]
        out.append(f"| {r['reader']} | {f_ok}/{f_n} ({f_ok / f_n:.1%}) | **{c_ok}/{c_n}** | {d_ok}/{d_n} | {r['seconds']} s |")
    for r in results:
        out += ["", f"## Reader: {r['reader']}", "",
                "| # | Scenario | Path | Fields | Expected | Got | After human | ✓ |", "|---|---|---|---|---|---|---|---|"]
        for row in r["rows"]:
            if row["group"] != "corpus":
                continue
            n = len(row["header"]) + len(row["lines"])
            good = n - len(row["wrong_fields"])
            after = f"{row['after']}" if row["after"] else ""
            out.append(f"| {row['id']} | {row['scenario']} | {row['path']} | {good}/{n} | {row['expected']} | "
                       f"{row['got']} | {after} | {'✅' if row['ok'] else '❌'} |")
        misses = [(row["id"], row["wrong_fields"]) for row in r["rows"] if row["wrong_fields"]]
        if misses:
            out += ["", "Fields read wrongly:"] + [f"- {i}: {', '.join(w)}" for i, w in misses]
        bad = [row for row in r["rows"] if not row["ok"]]
        if bad:
            out += ["", "Decision mismatches:"] + [f"- {b['id']}: expected {b['expected']}, got {b['got']}" for b in bad]
    return "\n".join(out) + "\n"


def main():
    load_env()
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reader", default="auto", choices=["auto", "offline", "llm", "oracle"])
    p.add_argument("--all", action="store_true", help="offline + oracle (+ llm if a key is configured)")
    p.add_argument("--out", default=str(ROOT / "eval" / "report.md"))
    args = p.parse_args()
    readers = (["offline", "oracle"] + (["llm"] if LLMClient().providers else [])) if args.all else [args.reader]
    results = []
    for reader in readers:
        with tempfile.TemporaryDirectory(prefix=f"pt-eval-{reader}-") as tmp:
            res = evaluate(reader, Path(tmp))
        results.append(res)
        f_ok, f_n = res["fields"]
        c_ok, c_n = res["corpus_decisions"]
        print(f"{reader:8} fields {f_ok}/{f_n} ({f_ok / f_n:.1%})   demo decisions {c_ok}/{c_n}   "
              f"all decisions {res['decisions'][0]}/{res['decisions'][1]}   {res['seconds']} s")
        for row in res["rows"]:
            flag = "✅" if row["ok"] else "❌"
            extra = f"  wrong: {', '.join(row['wrong_fields'])}" if row["wrong_fields"] else ""
            after = f" → {row['after']}" if row["after"] else ""
            print(f"   {flag} {row['id']:28} {row['path']:7} expected {row['expected']:26} got {row['got']}{after}{extra}")
    Path(args.out).write_text(render(results))
    print(f"report → {Path(args.out).relative_to(ROOT)}")
    sys.exit(0 if all(r["decisions"][0] == r["decisions"][1] for r in results) else 1)


if __name__ == "__main__":
    main()
