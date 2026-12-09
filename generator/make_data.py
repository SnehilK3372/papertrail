"""Generate the synthetic world: master-data CSVs, invoice PDFs (digital + scanned), ground truth.

    python generator/make_data.py

Outputs
  data/master/*.csv              vendor master, PO register, GRN log (stand-ins for an ERP)
  data/invoices/*.pdf            the 12 demo invoices, named in demo order
  data/seed_history/*.pdf        earlier invoices that make the dashboard look lived-in
  data/expected/*.json           ground truth: what is printed + the expected decision
  data/manifest.json             processing order for reset / eval
"""
from __future__ import annotations

import csv
import io
import json
import sys
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import numpy as np
import pymupdf
from jinja2 import Environment, FileSystemLoader
from PIL import Image, ImageFilter
from weasyprint import HTML

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "generator"))

from app.money import fmt_indian, fmt_western, q2, words_indian  # noqa: E402
from app.rules import gstin as gst  # noqa: E402
import spec  # noqa: E402

DATA = ROOT / "data"
TEMPLATES = Environment(loader=FileSystemLoader(ROOT / "generator" / "templates"), autoescape=True)


def money_fmt(style: str):
    return fmt_western if style == "western" else fmt_indian


def qty_fmt(q) -> str:
    q = Decimal(q)
    return f"{q:,.0f}" if q == q.to_integral() else f"{q:,.2f}"


def build_world():
    buyer = dict(spec.BUYER)
    buyer["gstin"] = gst.make(buyer["state_code"], buyer["pan"])
    vendors = {}
    for v in spec.VENDORS:
        v = dict(v)
        v["gstin"] = gst.make(v["state_code"], v["pan"])
        v["state_name"] = gst.STATES.get(v["state_code"], "")
        vendors[v["id"]] = v
    return buyer, vendors


def write_master(buyer, vendors):
    out = DATA / "master"
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "vendors.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["vendor_id", "legal_name", "aliases", "pan", "gstin", "state_code", "address", "phone",
                    "email", "bank_name", "bank_account", "ifsc", "status", "category", "payment_terms_days"])
        for v in vendors.values():
            w.writerow([v["id"], v["legal_name"], "|".join(v["aliases"]), v["pan"], v["gstin"], v["state_code"],
                        v["address"], v["phone"], v["email"], v["bank_name"], v["bank_account"], v["ifsc"],
                        v["status"], v["category"], v["payment_terms_days"]])
    with open(out / "purchase_orders.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["po_no", "vendor_id", "po_date", "po_type", "status", "note"])
        for po in spec.POS:
            w.writerow([po["po_no"], po["vendor_id"], po["po_date"], po["po_type"], po.get("status", "open"),
                        po.get("note", "")])
    with open(out / "po_lines.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["po_no", "line_no", "description", "hsn_sac", "uom", "qty", "unit_price", "gst_rate", "receipt"])
        for po in spec.POS:
            for i, (desc, hsn, uom, qty, price, rate, receipt) in enumerate(po["lines"], start=1):
                w.writerow([po["po_no"], i, desc, hsn, uom, qty, f"{price:.2f}", f"{rate}", receipt])
    with open(out / "grns.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["grn_no", "po_no", "grn_date"])
        for g in spec.GRNS:
            w.writerow([g["grn_no"], g["po_no"], g["grn_date"]])
    with open(out / "grn_lines.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["grn_no", "po_no", "line_no", "qty_received"])
        for g in spec.GRNS:
            for line_no, qty in g["lines"]:
                w.writerow([g["grn_no"], g["po_no"], line_no, qty])
    (out / "buyer.json").write_text(json.dumps(buyer, indent=2))


def compute(inv, vendor, buyer):
    """Compute what the invoice prints: line amounts, taxable value, taxes, total."""
    rate = Decimal("18")
    intra = vendor["state_code"] == buyer["state_code"]
    incl = inv.get("incl_tax", False)
    lines = []
    for raw in inv["lines"]:
        desc, hsn, qty, uom, price = raw[:5]
        period = raw[5] if len(raw) > 5 else None
        amount = q2(Decimal(qty) * price)
        base = q2(amount / (1 + rate / 100)) if incl else amount
        lines.append(dict(desc=desc, hsn=hsn, qty=Decimal(qty), uom=uom, price=price, amount=amount,
                          base=base, period=period))
    taxable = sum((l["base"] for l in lines), Decimal(0))
    if incl:
        total = sum((l["amount"] for l in lines), Decimal(0))
        tax = total - taxable
    else:
        tax = q2(taxable * rate / 100)
        total = taxable + tax
    cgst = sgst = q2(tax / 2) if intra else None
    igst = None if intra else tax
    return dict(lines=lines, taxable=taxable, cgst=cgst, sgst=sgst, igst=igst, total=total, rate=rate,
                intra=intra, incl=incl)


def render(inv, vendor, buyer, calc, out_pdf: Path, env: Environment = TEMPLATES):
    style = vendor["style"]
    fmt = money_fmt(style["numbers"])
    d = date.fromisoformat(inv["date"])
    doc_type = inv.get("doc_type", "invoice")
    bank = inv.get("bank") or {k: vendor[k] for k in ("bank_name", "bank_account", "ifsc")}
    ctx_lines = []
    for i, l in enumerate(calc["lines"], start=1):
        ctx_lines.append(dict(sn=i, desc=l["desc"], hsn=l["hsn"], qty_str=qty_fmt(l["qty"]), uom=l["uom"],
                              rate_str=fmt(l["price"]), amount_str=fmt(l["amount"]),
                              period=l["period"] or ""))
    hsn_rows = {}
    for l in calc["lines"]:
        hsn_rows.setdefault(l["hsn"], Decimal(0))
        hsn_rows[l["hsn"]] += l["base"]
    t = dict(
        subtotal_str=fmt(calc["taxable"]), total_str=fmt(calc["total"]),
        cgst_str=fmt(calc["cgst"]) if calc["cgst"] is not None else "",
        sgst_str=fmt(calc["sgst"]) if calc["sgst"] is not None else "",
        igst_str=fmt(calc["igst"]) if calc["igst"] is not None else "",
        rate=f"{calc['rate']:.0f}", rate_half=f"{calc['rate'] / 2:.0f}", intra=calc["intra"],
        words=words_indian(calc["total"]),
        qty_total=qty_fmt(sum(l["qty"] for l in calc["lines"])) if style["template"] == "tally" else "",
        hsn_rows=[dict(hsn=h, taxable=fmt(v), tax=fmt(q2(v * calc["rate"] / 100))) for h, v in hsn_rows.items()],
    )
    title = {"invoice": "TAX INVOICE", "quotation": "QUOTATION"}[doc_type]
    ctx_inv = dict(
        title=title, number=inv.get("number"),
        no_label="Quotation No." if doc_type == "quotation" else "Invoice No.",
        kind_word="quotation" if doc_type == "quotation" else "invoice",
        date_str=d.strftime(style["date_fmt"]),
        due_str=(d + timedelta(days=vendor["payment_terms_days"])).strftime(style["date_fmt"]),
        po_ref=inv.get("po_ref"), note=inv.get("note"),
        period_label=inv.get("period") or "",
        place_of_supply="Karnataka (29)", incl=calc["incl"],
    )
    html = env.get_template(f"{style['template']}.html").render(v=vendor, b=buyer, inv=ctx_inv, lines=ctx_lines,
                                                                     t=t, bank=bank)
    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    HTML(string=html, base_url=str(ROOT)).write_pdf(out_pdf)


def scanify(pdf_path: Path, angle: float, seed: int, shadow: bool = False) -> None:
    """Turn a clean PDF into a 'phone scan': tint, shadow, noise, blur, rotation, JPEG artefacts.
    The result has NO text layer, so the pipeline must take the scan path."""
    doc = pymupdf.open(pdf_path)
    pix = doc[0].get_pixmap(dpi=200)
    doc.close()
    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.float32) * (np.array([248, 243, 230]) / 255.0)
    h, w = arr.shape[:2]
    if shadow:
        grad = np.outer(np.linspace(0.88, 1.0, h), np.linspace(0.80, 1.0, w))[..., None]
        arr *= grad
    arr += rng.normal(0, 6.0, arr.shape)
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.6))
    img = img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=(214, 212, 205))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=58)
    buf.seek(0)
    Image.open(buf).convert("RGB").save(pdf_path, "PDF", resolution=200)


def truth(inv, vendor, buyer, calc):
    bank = inv.get("bank") or {k: vendor[k] for k in ("bank_name", "bank_account", "ifsc")}
    s = lambda x: None if x is None else f"{x:.2f}"
    return {
        "doc_type": inv.get("doc_type", "invoice"),
        "vendor_name": vendor["legal_name"],
        "vendor_gstin": vendor["gstin"],
        "buyer_gstin": buyer["gstin"],
        "invoice_number": inv.get("number"),
        "invoice_date": inv["date"],
        "due_date": None,
        "po_reference_raw": inv.get("po_ref"),
        "currency": "INR",
        "amounts_include_tax": calc["incl"],
        "service_period": inv.get("period"),
        "subtotal": s(calc["taxable"]),
        "cgst": s(calc["cgst"]), "sgst": s(calc["sgst"]), "igst": s(calc["igst"]),
        "total": s(calc["total"]),
        "bank_account_number": bank["bank_account"],
        "bank_ifsc": bank["ifsc"],
        "notes": inv.get("note"),
        "line_items": [
            {"description": l["desc"], "hsn_sac": l["hsn"], "quantity": f"{l['qty']}", "unit_price": s(l["price"]),
             "amount": s(l["amount"]), "tax_rate_pct": "18", "service_period": l["period"]}
            for l in calc["lines"]
        ],
    }


def main():
    buyer, vendors = build_world()
    write_master(buyer, vendors)
    manifest = {"seed": [], "corpus": []}
    (DATA / "expected").mkdir(parents=True, exist_ok=True)
    for group, items, folder in (("seed", spec.SEED, DATA / "seed_history"), ("corpus", spec.CORPUS, DATA / "invoices")):
        for inv in items:
            vendor = vendors[inv["vendor_id"]]
            calc = compute(inv, vendor, buyer)
            pdf = folder / f"{inv['id']}.pdf"
            render(inv, vendor, buyer, calc, pdf)
            if inv.get("scan"):
                sc = inv["scan"]
                scanify(pdf, sc["angle"], sc["seed"], sc.get("shadow", False))
            record = {
                "id": inv["id"], "group": group, "file": str(pdf.relative_to(ROOT)),
                "vendor_id": inv["vendor_id"], "scenario": inv.get("scenario", "history"),
                "scan": bool(inv.get("scan")),
                "truth": truth(inv, vendor, buyer, calc),
                "expected": inv["expected"], "human": inv.get("human"),
            }
            (DATA / "expected" / f"{inv['id']}.json").write_text(json.dumps(record, indent=2))
            manifest[group].append({"id": inv["id"], "file": record["file"], "expected": inv["expected"],
                                    "human": inv.get("human")})
            print(f"  {group:6} {inv['id']:28} total {fmt_indian(calc['total']):>14}  "
                  f"{'scan' if inv.get('scan') else 'digital'}")
    (DATA / "manifest.json").write_text(json.dumps(manifest, indent=2))
    print(f"buyer GSTIN {buyer['gstin']}; {len(manifest['seed'])} seed + {len(manifest['corpus'])} corpus invoices")


if __name__ == "__main__":
    main()
