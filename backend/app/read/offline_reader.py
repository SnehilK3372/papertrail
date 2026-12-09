"""Offline reader: layout-aware rules over words-with-positions. No API key needed.

How it reads:
  * header fields - find a label ("Invoice No.", "Inv #", "Bill No", "Buyer's Order No.") and take the value
    to its RIGHT on the same line, or BELOW it in the same column (grid layouts like Tally)
  * line items   - find the table header, then parse each row from the right:
                   amount <- rate <- qty <- HSN, skipping unit words ("Nos", "Lot") and percentages
  * totals       - first money value after a label (CGST, IGST, Total...) on the same line
  * GSTINs       - pattern + checksum; on scans, OCR confusions are repaired only if the checksum validates

It is the fallback when no LLM key is configured, and it is deliberately conservative: when a value
isn't clearly there it returns None (never a guess). Every value carries the line it came from as evidence.
"""
from __future__ import annotations

import re
from decimal import Decimal

from app.models import Evidence, InvoiceExtraction, LineItem
from app.money import to_dec
from app.read.source import Line, SourceDoc, Word
from app.rules import gstin as gst
from app.rules.dates import DATE_FIND, PERIOD_FIND

MONEY = re.compile(r"(?<![\d,.])\d[\d,]*\.\d{2}(?![\d%])")
MONEY_TOKEN = re.compile(r"^₹?\d[\d,]*\.\d{2}$")
INT_TOKEN = re.compile(r"^\d[\d,]*$")
NUM_TOKEN = re.compile(r"^\d[\d,]*(?:\.\d+)?$")
PCT_TOKEN = re.compile(r"^@?\d{1,2}(?:\.\d+)?%$")
HSN_TOKEN = re.compile(r"^\d{4,8}$")
UNIT_WORDS = {"nos", "no", "no.", "pcs", "pc", "box", "boxes", "ream", "reams", "roll", "rolls", "job", "lot",
              "month", "months", "set", "sets", "kg", "unit", "units", "ea", "each", "mtr", "m", "₹", "rs", "rs."}

LABELS = {
    "invoice_number": [r"invoice\s*(?:no|number|num)\b\.?", r"\binv\s*(?:#|no\b\.?)", r"\bbill\s*no\b\.?",
                       r"quotation\s*no\b\.?"],
    "due_date": [r"\bdue\s*date\b"],
    "invoice_date": [r"invoice\s*date\b", r"\bbill\s*date\b", r"\bdated\b", r"(?<!due )\bdate\b"],
    "po_reference_raw": [r"buyer'?s\s*order\s*no\b\.?", r"purchase\s*order(?:\s*(?:no|number)\b\.?)?",
                         r"\bp\.?\s*o\.?\s*(?:no|number|ref(?:erence)?|#)\b\.?", r"\byour\s*po\b",
                         r"\border\s*ref\b\.?"],
    "service_period": [r"service\s*period\b"],
}
ALL_LABELS = re.compile("|".join(p for ps in LABELS.values() for p in ps) +
                        r"|\bterms\b|\bplace\s*of\s*supply\b|mode/terms|dispatched|destination|"
                        r"\bdue\s*date\b|\bgstin\b|\bph\b:?", re.IGNORECASE)

TITLE_TYPES = [
    (re.compile(r"\bquotation\b|\bquote\b", re.I), "quotation"),
    (re.compile(r"pro\s*-?\s*forma", re.I), "proforma"),
    (re.compile(r"credit\s*note", re.I), "credit_note"),
    (re.compile(r"\bstatement\b", re.I), "statement"),
    (re.compile(r"\binvoice\b|\bbill\b", re.I), "invoice"),
]
HEADER_ROW = re.compile(r"(description|particulars|\bitem|\bservice|goods)", re.I)
HEADER_ROW_2 = re.compile(r"(\bqty\b|quantity|amount)", re.I)
STOP_ROW = re.compile(r"^\s*(sub\s*-?\s*total|taxable|total|cgst|sgst|igst|amount\s*(in\s*words|chargeable)|"
                      r"rupees|inr\s+rupees|grand)", re.I)
INCL_TAX = re.compile(r"incl(?:\.|usive|uding)?\s*(?:of\s*)?(?:gst|tax)", re.I)

TOTAL_LABELS = {
    "subtotal": re.compile(r"\b(sub\s*-?\s*total|taxable\s*value|total\s*taxable(?:\s*value)?|total\s*before\s*tax)\b", re.I),
    "cgst": re.compile(r"\bCGST\b", re.I),
    "sgst": re.compile(r"\b(SGST|UTGST)\b", re.I),
    "igst": re.compile(r"\bIGST\b", re.I),
    "total": re.compile(r"\b(grand\s*total|total\s*due|total\s*amount|invoice\s*total|amount\s*payable|total)\b", re.I),
}
IFSC_LABEL = re.compile(r"\bIFS(?:C|\s*code)\b", re.I)
NOT_GRAND_TOTAL = re.compile(r"sub\s*-?\s*total|taxable|total\s*tax|tax\s*amount", re.I)


def _fix_ocr_numbers(text: str, scan: bool = False) -> str:
    text = re.sub(r"(\d),\s+(\d{3}(?:,\d{2,3})*\.\d{2})\b", r"\1,\2", text)   # '28, 320.00' -> '28,320.00'
    if scan:
        # '44,84' -> '44.84': a comma + exactly two digits is never thousands grouping (Indian or Western)
        text = re.sub(r"(?<![\d,.])(\d{1,3}),(\d{2})(?![\d,.])", r"\1.\2", text)
    return text


def _collapse_spaced(text: str) -> str:
    return re.sub(r"\b(?:[A-Z] ){3,}[A-Z]\b", lambda m: m.group(0).replace(" ", ""), text)  # I N V O I C E


class _Page:
    """Helper: label lookups over one document's lines."""

    def __init__(self, src: SourceDoc):
        self.src = src
        self.lines = src.lines
        self.gap = 14.0 if src.kind == "digital" else 18.0

    @staticmethod
    def spans(line: Line) -> list[tuple[int, int, Word]]:
        out, pos = [], 0
        for w in line.words:
            out.append((pos, pos + len(w.text), w))
            pos += len(w.text) + 1
        return out

    def find_label(self, patterns: list[str], start: int = 0):
        """First (line_index, label_words) matching any pattern, trying patterns in priority order."""
        for pat in patterns:
            rx = re.compile(pat, re.I)
            for i in range(start, len(self.lines)):
                line = self.lines[i]
                m = rx.search(line.text)
                if not m:
                    continue
                words = [w for (a, b, w) in self.spans(line) if a < m.end() and b > m.start()]
                if words:
                    return i, words
        return None

    def value_right(self, i: int, label_words: list[Word]) -> tuple[str, list[Word]]:
        line = self.lines[i]
        after = [w for w in line.words if w.x0 >= label_words[-1].x1 - 0.5 and w not in label_words]
        out: list[Word] = []
        prev_x1 = label_words[-1].x1
        for w in after:
            if w.text in (":", "-", "|"):
                prev_x1 = w.x1
                continue
            if out and w.x0 - prev_x1 > self.gap:
                break
            if not out and w.x0 - prev_x1 > 120:
                break
            if ALL_LABELS.match(w.text):
                break
            out.append(w)
            prev_x1 = w.x1
        # stop if a new label begins inside the collected words (a label is never a value)
        text = " ".join(w.text for w in out).lstrip(":-| ").strip()
        m = ALL_LABELS.search(text)
        if m:
            text = text[: m.start()].strip()
        return text, out

    def value_below(self, i: int, label_words: list[Word]) -> tuple[str, list[Word]]:
        line = self.lines[i]
        x_left = label_words[0].x0 - 3
        right_neighbours = [w.x0 for w in line.words if w.x0 > label_words[-1].x1 + 4 and ALL_LABELS.match(w.text)]
        x_right = min(right_neighbours) - 2 if right_neighbours else x_left + 220
        for j in range(i + 1, min(i + 3, len(self.lines))):
            below = self.lines[j]
            if below.top - line.bottom > 26:
                break
            words = [w for w in below.words if x_left <= w.x0 < x_right]
            if words:
                text = " ".join(w.text for w in words).strip()
                if ALL_LABELS.match(text):      # the cell below is another label: our value is blank
                    return "", []
                return text, words
        return "", []

    def labelled(self, field: str) -> tuple[str | None, str | None]:
        hit = self.find_label(LABELS[field])
        if not hit:
            return None, None
        i, label_words = hit
        value, _ = self.value_right(i, label_words)
        quote = self.lines[i].text
        if not value or not re.search(r"[A-Za-z0-9]", value):
            value, words = self.value_below(i, label_words)
            if value:
                quote = f"{' '.join(w.text for w in label_words)} {value}"
        return (value or None), quote


def _money_after(text: str, start: int) -> Decimal | None:
    m = MONEY.search(text, start)
    return to_dec(m.group(0)) if m else None


def _parse_row(text: str) -> LineItem | None:
    text = _fix_ocr_numbers(text)
    period_m = PERIOD_FIND.search(text)
    period = period_m.group(0) if period_m else None
    if period_m:
        text = (text[: period_m.start()] + " " + text[period_m.end():]).strip()
    tokens = [t for t in text.split() if not re.fullmatch(r"[|\[\]{}]+", t)]
    tokens = [t.strip("|[]") for t in tokens]
    tokens = [t for t in tokens if t]
    if not any(MONEY_TOKEN.match(t) for t in tokens):
        return None
    rev = list(reversed(tokens))
    k = 0

    def skip_noise():
        nonlocal k
        rate = None
        while k < len(rev) and (rev[k].lower() in UNIT_WORDS or PCT_TOKEN.match(rev[k])):
            if PCT_TOKEN.match(rev[k]):
                rate = to_dec(rev[k].strip("@%"))
            k += 1
        return rate

    tax_rate = skip_noise()
    if k >= len(rev) or not MONEY_TOKEN.match(rev[k]):
        return None
    amount = to_dec(rev[k].lstrip("₹"))
    k += 1
    tax_rate = skip_noise() or tax_rate
    unit_price = qty = None
    if k < len(rev) and MONEY_TOKEN.match(rev[k]):
        unit_price = to_dec(rev[k].lstrip("₹"))
        k += 1
        tax_rate = skip_noise() or tax_rate
        if k < len(rev) and NUM_TOKEN.match(rev[k]):
            qty = to_dec(rev[k])
            k += 1
    hsn = None
    unit = None
    if k < len(rev) and rev[k].lower() in UNIT_WORDS:
        unit = rev[k]
        k += 1
    if k < len(rev) and HSN_TOKEN.match(rev[k]) and k + 1 < len(rev):
        hsn = rev[k]
        k += 1
    rest = list(reversed(rev[k:]))
    if rest and re.fullmatch(r"\d{1,3}", rest[0]) and len(rest) > 1:
        rest = rest[1:]                       # serial number
    description = " ".join(rest).strip(" -,")
    if not description:
        return None
    if qty is None and unit_price is None:   # services row: single amount
        qty, unit_price = Decimal(1), amount
    return LineItem(description=description, hsn_sac=hsn, quantity=qty, unit=unit, unit_price=unit_price,
                    amount=amount, tax_rate_pct=tax_rate, service_period=period)


def find_ifsc(texts: list[str]) -> tuple[str | None, str | None]:
    """Find the bank IFSC. A line with an "IFSC" / "IFS Code" label wins, taking the code after the label.
    Without a label, a candidate needs a digit in its branch part: the bare pattern (4 letters, 0 or O,
    6 characters) also fits ordinary words, e.g. PHOTOGRAPHY = PHOT + O + GRAPHY."""
    for t in texts:
        label = IFSC_LABEL.search(t)
        if label:
            hits = list(gst.IFSC_FIND.finditer(t.upper()))
            hits.sort(key=lambda m: m.start() < label.end())        # codes after the label first
            if hits:
                return gst.normalize_ifsc(hits[0].group(0)), t
    for t in texts:
        for m in gst.IFSC_FIND.finditer(t.upper()):
            if re.search(r"\d", m.group(0)[5:]):
                return gst.normalize_ifsc(m.group(0)), t
    return None, None


def read(src: SourceDoc, buyer_gstin: str | None = None) -> InvoiceExtraction:
    page = _Page(src)
    lines = src.lines
    texts = [_collapse_spaced(_fix_ocr_numbers(l.text, scan=src.kind == "scan")) for l in lines]
    full = "\n".join(texts)
    ev: list[Evidence] = []

    def add(field: str, quote: str | None):
        if quote:
            ev.append(Evidence(field=field, quote=quote.strip(), page=1))

    # -- document type: title words near the top
    doc_type = "invoice"
    for t in texts[:12]:
        hit = next((dt for rx, dt in TITLE_TYPES if rx.search(t)), None)
        if hit:
            doc_type = hit
            add("doc_type", t)
            break

    # -- GSTINs
    gstins = gst.find_all(full, ocr=src.kind == "scan")
    vendor_gstin = next((g for g in gstins if g != buyer_gstin), None)
    buyer = next((g for g in gstins if g == buyer_gstin), None)
    for name, value in (("vendor_gstin", vendor_gstin), ("buyer_gstin", buyer)):
        if value:
            q = next((t for t in texts if value in t.replace(" ", "").upper()), None)
            if q is None and src.kind == "scan":
                q = next((t for t in texts if "GSTIN" in t.upper() and value[:8] in t.upper()), None)
            add(name, q)

    # -- vendor name: tallest text near the top that isn't a title or label
    vendor_name, best_h = None, 0.0
    for line in lines[:8]:
        t = _collapse_spaced(line.text)
        clean = re.split(r"\b(tax\s+invoice|invoice\s+no|invoice|quotation|dealers\s+in)\b", t, flags=re.I)[0].strip(" ·|-")
        if len(clean) < 3 or re.search(r"\d{5}|gstin|@|original\s+for", clean, re.I):
            continue
        h = max(w.bottom - w.top for w in line.words)
        if h > best_h + 0.5:
            vendor_name, best_h = clean, h
    add("vendor_name", vendor_name)

    # -- labelled header fields
    fields: dict[str, str | None] = {}
    for field in ("invoice_number", "due_date", "invoice_date", "po_reference_raw", "service_period"):
        value, quote = page.labelled(field)
        if field == "invoice_number" and value:
            tok = next((t for t in value.split() if re.search(r"\d", t)), None)
            value = tok.strip(":") if tok and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/\-.]*", tok.strip(":")) else None
        elif field in ("invoice_date", "due_date") and value:
            m = DATE_FIND.search(value)
            value = m.group(0) if m else None
        elif field == "po_reference_raw" and value:
            value = value if len(re.sub(r"\D", "", value)) >= 3 else None
            if value:
                value = re.split(r"\s{2,}|\b(?:dated|date)\b", value, flags=re.I)[0].strip()
        elif field == "service_period" and value:
            m = PERIOD_FIND.search(value)
            value = m.group(0) if m else None
        fields[field] = value
        if value:
            add(field, quote)

    # -- line items
    items: list[LineItem] = []
    header_idx = next((i for i, t in enumerate(texts) if HEADER_ROW.search(t) and HEADER_ROW_2.search(t)), None)
    if header_idx is not None:
        last_row = None
        for i in range(header_idx + 1, len(texts)):
            t = texts[i]
            if STOP_ROW.search(t):
                break
            item = _parse_row(t)
            if item:
                items.append(item)
                add(f"line_items[{len(items) - 1}]", t)
                last_row = i
            elif (last_row == i - 1 and items and re.search(r"[A-Za-z]{2}", t) and not MONEY.search(t)
                  and lines[i].top - lines[last_row].bottom < 6):
                items[-1].description = f"{items[-1].description} {t.strip()}".strip()   # wrapped description
                last_row = i
    if fields.get("service_period"):
        for it in items:
            it.service_period = it.service_period or fields["service_period"]

    # -- totals
    totals: dict[str, Decimal | None] = {k: None for k in TOTAL_LABELS}
    start = header_idx or 0
    for key, rx in TOTAL_LABELS.items():
        best, best_quote = None, None
        for t in texts[start:]:
            m = rx.search(t)
            if not m:
                continue
            if key == "total" and NOT_GRAND_TOTAL.search(t):
                continue
            if key == "subtotal" and re.search(r"incl", t, re.I):
                continue
            val = _money_after(t, m.end())
            if val is None:
                continue
            if key == "total":
                if best is None or val > best:
                    best, best_quote = val, t
            else:
                best, best_quote = val, t
                break
        totals[key] = best
        add(key, best_quote)

    # -- tax inclusive pricing?
    incl = bool(INCL_TAX.search("\n".join(texts[: (header_idx or 0) + 2])))
    if incl:
        add("amounts_include_tax", next((t for t in texts if INCL_TAX.search(t)), None))

    # -- tax rate per line, from the totals when the table doesn't print it
    base = totals["subtotal"] or (sum((it.amount for it in items if it.amount), Decimal(0)) if items and not incl else None)
    tax = sum((v for v in (totals["cgst"], totals["sgst"], totals["igst"]) if v), Decimal(0))
    if base and tax:
        rate = (tax / base * 100).quantize(Decimal("0.01"))
        for it in items:
            it.tax_rate_pct = it.tax_rate_pct or rate

    # -- bank details
    acct, acct_quote = None, None
    for t in texts:
        m = re.search(r"(?:a/?c|account)\s*(?:no|number|#)?\.?\s*[:.]?\s*(\d[\d ]{7,22}\d)", t, re.I)
        if m:
            acct, acct_quote = m.group(1).replace(" ", ""), t
            break
    add("bank_account_number", acct_quote)
    ifsc, ifsc_quote = find_ifsc(texts)
    add("bank_ifsc", ifsc_quote)

    notes = [t for t in texts if re.match(r"^\s*(note|please\s+note)\b", t, re.I)]

    return InvoiceExtraction(
        doc_type=doc_type, vendor_name=vendor_name, vendor_gstin=vendor_gstin, buyer_gstin=buyer,
        invoice_number=fields.get("invoice_number"), invoice_date=fields.get("invoice_date"),
        due_date=fields.get("due_date"), po_reference_raw=fields.get("po_reference_raw"),
        amounts_include_tax=incl, service_period=fields.get("service_period"), line_items=items,
        subtotal=totals["subtotal"], cgst=totals["cgst"], sgst=totals["sgst"], igst=totals["igst"],
        total=totals["total"], bank_account_number=acct, bank_ifsc=ifsc,
        notes=" ".join(notes) or None, evidence=ev,
    )
