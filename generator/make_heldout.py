"""Generate the held-out invoices (unseen layouts) and their ground truth.

    python generator/make_heldout.py

Outputs
  data/heldout/*.pdf             12 invoices in 4 layouts the reader was not built against (4 are phone scans)
  data/heldout/expected/*.json   what each PDF prints, in the same format as data/expected/
  data/heldout/manifest.json     file list for eval/run_heldout.py

Reuses compute(), render(), scanify() and truth() from make_data.py, so totals, tax and rounding follow
exactly the same rules as the demo corpus. Only the templates (generator/templates/heldout/) and the
vendors (heldout_spec.py) are new.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "generator"))

import heldout_spec as hs  # noqa: E402
from make_data import build_world, compute, fmt_indian, gst, render, scanify, truth  # noqa: E402

OUT = ROOT / "data" / "heldout"
ENV = Environment(loader=FileSystemLoader(ROOT / "generator" / "templates" / "heldout"), autoescape=True)


def vendors() -> dict:
    out = {}
    for v in hs.VENDORS:
        v = dict(v)
        v["gstin"] = gst.make(v["state_code"], v["pan"])
        v["state_name"] = gst.STATES.get(v["state_code"], "")
        out[v["id"]] = v
    return out


def main():
    buyer, _ = build_world()
    vs = vendors()
    (OUT / "expected").mkdir(parents=True, exist_ok=True)
    manifest = []
    for inv in hs.INVOICES:
        vendor = vs[inv["vendor_id"]]
        calc = compute(inv, vendor, buyer)
        pdf = OUT / f"{inv['id']}.pdf"
        render(inv, vendor, buyer, calc, pdf, env=ENV)
        if inv.get("scan"):
            sc = inv["scan"]
            scanify(pdf, sc["angle"], sc["seed"], sc.get("shadow", False))
        record = {
            "id": inv["id"], "file": str(pdf.relative_to(ROOT)), "vendor_id": inv["vendor_id"],
            "layout": vendor["style"]["template"], "scan": bool(inv.get("scan")),
            "truth": truth(inv, vendor, buyer, calc),
        }
        (OUT / "expected" / f"{inv['id']}.json").write_text(json.dumps(record, indent=2) + "\n")
        manifest.append({"id": inv["id"], "file": record["file"], "layout": record["layout"], "scan": record["scan"]})
        print(f"  {inv['id']:28} {record['layout']:10} total {fmt_indian(calc['total']):>14}  "
              f"{'scan' if inv.get('scan') else 'digital'}")
    (OUT / "manifest.json").write_text(json.dumps({"buyer_gstin": buyer["gstin"], "buyer_name": buyer["name"],
                                                   "invoices": manifest}, indent=2) + "\n")
    print(f"{len(manifest)} held-out invoices -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
