"""Robustness check for the scan path: re-scan invoice 07 with new random angles / noise / shadows
and measure how often the offline reader gets every field and line right.

    python generator/scan_robustness.py [--n 20]
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import tempfile
from decimal import Decimal as D
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "generator")]

import make_data  # noqa: E402
import spec  # noqa: E402
from app.read.offline_reader import read  # noqa: E402
from app.read.source import load  # noqa: E402
from app.rules.invoice_no import canonical  # noqa: E402


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--n", type=int, default=20)
    args = p.parse_args()
    buyer, vendors = make_data.build_world()
    inv = next(i for i in spec.CORPUS if i["id"] == "07_lakshmi_scan")
    truth = json.loads((ROOT / "data/expected/07_lakshmi_scan.json").read_text())["truth"]
    rng = random.Random(2026)
    tmp = Path(tempfile.mkdtemp())
    ok = 0
    try:
        for k in range(args.n):
            seed, angle, shadow = 100 + k, round(rng.uniform(-6, 6), 1), rng.random() < 0.7
            pdf = tmp / f"scan_{seed}.pdf"
            make_data.render(inv, vendors["V005"], buyer, make_data.compute(inv, vendors["V005"], buyer), pdf)
            make_data.scanify(pdf, angle, seed, shadow)
            src = load(pdf)
            ex = read(src, buyer["gstin"])
            checks = {
                "gstin": ex.vendor_gstin == truth["vendor_gstin"],
                "number": canonical(ex.invoice_number) == canonical(truth["invoice_number"]),
                "total": ex.total == D(truth["total"]),
                "taxes": ex.cgst == D(truth["cgst"]) and ex.sgst == D(truth["sgst"]),
                "incl": ex.amounts_include_tax,
                "lines": len(ex.line_items) == len(truth["line_items"]) and all(
                    a.amount == D(b["amount"]) and a.quantity == D(b["quantity"]) and a.unit_price == D(b["unit_price"])
                    for a, b in zip(ex.line_items, truth["line_items"])),
            }
            bad = [name for name, good in checks.items() if not good]
            ok += not bad
            print(f"seed {seed} angle {angle:+.1f}° shadow={'y' if shadow else 'n'} de-skew {src.skew_degrees[0]:+.1f}° "
                  f"OCR {src.ocr_confidence}%  {'OK' if not bad else 'missed: ' + ', '.join(bad)}")
    finally:
        shutil.rmtree(tmp)
    print(f"\n{ok}/{args.n} unseen scans read with every checked field correct")


if __name__ == "__main__":
    main()
