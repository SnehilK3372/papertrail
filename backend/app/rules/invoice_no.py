"""Canonical invoice numbers, so re-formatted re-sends are recognised as the same invoice.

    INV/26-27/0087  ->  INV87
    INV-87          ->  INV87
    AOS/2627/0583   ->  AOS583
"""
from __future__ import annotations

import re

_FY_SEP = re.compile(r"(?<!\d)(?:20)?(\d{2})\s*[-/]\s*(?:20)?(\d{2})(?!\d)")
_FY_COMPACT = re.compile(r"(?<![0-9A-Z])(\d{2})(\d{2})(?![0-9A-Z])")


def _is_fy(a: str, b: str) -> bool:
    return (int(a) + 1) % 100 == int(b)


def canonical(number: str | None) -> str | None:
    if not number:
        return None
    s = number.upper().strip()

    # Remove fiscal-year tokens like 26-27, 2026-27, 26/27 ...
    def drop_sep(m: re.Match) -> str:
        return "/" if _is_fy(m.group(1), m.group(2)) else m.group(0)

    s = _FY_SEP.sub(drop_sep, s)

    # ... and compact ones like 2627, but only if other digits remain.
    def drop_compact(m: re.Match) -> str:
        if not _is_fy(m.group(1), m.group(2)):
            return m.group(0)
        rest = s[: m.start()] + s[m.end():]
        return "/" if re.search(r"\d", rest) else m.group(0)

    s = _FY_COMPACT.sub(drop_compact, s)
    s = re.sub(r"[^A-Z0-9]", "", s)
    s = re.sub(r"(?<!\d)0+(?=\d)", "", s)  # strip leading zeros of each number
    return s or None


def po_digits(ref: str | None) -> str:
    return re.sub(r"\D", "", ref or "")


def po_key_matches(ref: str | None, po_no: str) -> bool:
    """Does a free-text PO reference ('2026/1055', 'PO#1055', 'PO 1069') point at po_no?"""
    ref_digits = po_digits(ref)
    if len(ref_digits) < 3:
        return False
    po_all = po_digits(po_no)
    if ref_digits == po_all:
        return True
    groups = re.findall(r"\d+", po_no)
    last = groups[-1] if groups else ""
    return ref_digits == last or ref_digits.lstrip("0") == last.lstrip("0")
