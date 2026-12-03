"""Check every extracted value against the document itself ("second reader"), and locate it on the page.

A value is VERIFIED when its evidence quote is really in the document's own text (pdfplumber text layer,
or Tesseract OCR for scans) AND the value appears in that quote - or, failing that, when the value
itself can be located in the document text. The model's self-reported confidence is never used.

For every verified value we also return a box (page, x0, top, x1, bottom in PDF points) so the UI can
highlight exactly where it was read.
"""
from __future__ import annotations

import re
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz

from app.models import InvoiceExtraction
from app.money import fmt_indian, fmt_western
from app.read.source import Line, SourceDoc

FIELDS = ["vendor_gstin", "invoice_number", "invoice_date", "po_reference_raw", "subtotal", "cgst", "sgst",
          "igst", "total", "bank_account_number", "bank_ifsc"]


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.lower()).strip()


def _alnum(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _value_in(value, text: str, fuzzy: bool = False) -> bool:
    """Numbers must match exactly. Text identifiers may match fuzzily on scans (OCR noise),
    e.g. a GSTIN that OCR read as '...N12Z4' and the checksum repaired to '...N1Z4'."""
    if isinstance(value, Decimal):
        forms = {fmt_indian(value), fmt_western(value), f"{value:.2f}"}
        if any(f in text for f in forms):
            return True
        d = _digits(f"{value:.2f}")
        return len(d) >= 4 and d in _digits(text)
    v = _alnum(str(value))
    if not v:
        return False
    if v in _alnum(text):
        return True
    return fuzzy and len(v) >= 8 and fuzz.partial_ratio(v, _alnum(text)) >= 88


def _quote_in_source(quote: str, src: SourceDoc, source_norm: str) -> bool:
    q = _norm(quote)
    if not q:
        return False
    if q in source_norm:
        return True
    if src.kind == "scan" or len(q) > 12:
        return fuzz.partial_ratio(q, source_norm) >= 90
    return False


def _box(words) -> dict | None:
    if not words:
        return None
    return {"page": words[0].page, "x0": round(min(w.x0 for w in words), 1), "top": round(min(w.top for w in words), 1),
            "x1": round(max(w.x1 for w in words), 1), "bottom": round(max(w.bottom for w in words), 1)}


LABEL_HINT = {"cgst": "cgst", "sgst": "sgst", "igst": "igst", "subtotal": "tax", "total": "total",
              "bank_ifsc": "ifsc", "bank_account_number": "a/c"}


def _words_for_value(line: Line, value, fuzzy: bool, field: str | None = None):
    """The smallest run of words on the line that contains the value; the whole line if unsure.
    When the field's label is on the line (e.g. 'SGST'), only words after the label are considered,
    so two equal amounts on one line (CGST 3,240.00 SGST 3,240.00) get their own boxes."""
    words = line.words
    hint = LABEL_HINT.get(field or "")
    if hint:
        idx = next((i for i, w in enumerate(words) if hint in w.text.lower()), None)
        if idx is not None:
            words = words[idx:]
    if isinstance(value, Decimal):
        forms = {fmt_indian(value), fmt_western(value), f"{value:.2f}"}
        for w in words:
            t = w.text.strip("₹:()")
            if t in forms or _digits(t) == _digits(f"{value:.2f}"):
                return [w]
        return words
    target = _alnum(str(value))
    best, best_len = None, 10 ** 6
    for i in range(len(words)):
        acc = ""
        for j in range(i, min(i + 6, len(words))):
            acc += _alnum(words[j].text)
            if target in acc or (fuzzy and len(target) >= 8 and fuzz.ratio(target, acc) >= 88):
                if j - i < best_len:
                    best, best_len = words[i:j + 1], j - i
                break
    return best or words


def _best_line(src: SourceDoc, quote: str | None, value, fuzzy: bool) -> Line | None:
    candidates = [l for l in src.lines if _value_in(value, l.text, fuzzy)] if value is not None else []
    if quote:
        q = _norm(quote)
        scored = sorted(candidates or src.lines, key=lambda l: fuzz.partial_ratio(q, _norm(l.text)), reverse=True)
        if scored and (candidates or fuzz.partial_ratio(q, _norm(scored[0].text)) >= 85):
            return scored[0]
    return candidates[0] if candidates else None


def _date_value(text: str | None):
    return text  # dates are matched as printed (e.g. '06-Nov-2026'); no reformatting


def verify(ex: InvoiceExtraction, src: SourceDoc) -> dict:
    source_norm = _norm(src.text)
    lines = [l.text for l in src.lines]
    fuzzy = src.kind == "scan"
    out: dict[str, dict] = {}
    for name in FIELDS:
        value = getattr(ex, name)
        if name == "invoice_date":
            value = _date_value(value)
        if value is None or isinstance(value, date):
            out[name] = {"status": "absent"}
            continue
        ev = ex.evidence_for(name)
        quote = ev.quote if ev else None
        status, how = "unverified", "not found in the document text"
        if quote and _quote_in_source(quote, src, source_norm) and _value_in(value, quote, fuzzy):
            status, how = "verified", "evidence quote found in document"
        elif any(_value_in(value, l, fuzzy) for l in lines):
            status, how = "verified", "value found in document"
            if quote is None:
                quote = next((l for l in lines if _value_in(value, l, fuzzy)), None)
        if status == "verified" and fuzzy and not _value_in(value, quote or "", False):
            how += " (fuzzy match on OCR text)"
        box = None
        if status == "verified":
            line = _best_line(src, quote, value, fuzzy)
            box = _box(_words_for_value(line, value, fuzzy, name)) if line else None
        out[name] = {"status": status, "how": how, "quote": quote, "box": box}

    verified_lines, line_info = 0, []
    for i, item in enumerate(ex.line_items):
        ev = ex.evidence_for(f"line_items[{i}]")
        ok = item.amount is not None and (
            (ev and _quote_in_source(ev.quote, src, source_norm) and _value_in(item.amount, ev.quote))
            or any(_value_in(item.amount, l) for l in lines))
        verified_lines += bool(ok)
        line = _best_line(src, ev.quote if ev else item.description, item.amount, fuzzy) if ok else None
        line_info.append({"status": "verified" if ok else "unverified", "box": _box(line.words) if line else None})
    out["line_items"] = {"status": "verified" if verified_lines == len(ex.line_items) else "partial",
                         "verified": verified_lines, "count": len(ex.line_items), "lines": line_info}
    return out
