"""Date and service-period parsing. Ambiguous numeric dates follow Indian DD/MM convention."""
from __future__ import annotations

import re
from datetime import date, datetime

_FORMATS = [
    "%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%m-%y",
    "%d-%b-%Y", "%d-%b-%y", "%d %b %Y", "%d %B %Y", "%d-%B-%Y", "%b %d, %Y", "%B %d, %Y",
    "%d %b, %Y", "%d %B, %Y",
]

DATE_FIND = re.compile(
    r"\b(\d{4}-\d{2}-\d{2}"
    r"|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}"
    r"|\d{1,2}[\s\-](?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s\-,]+\d{2,4}"
    r"|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\s+\d{1,2},\s*\d{4})\b",
    re.IGNORECASE,
)

_MONTHS = {m: i for i, m in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), start=1)}
PERIOD_FIND = re.compile(
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*[\s\-',]*((?:20)?\d{2})\b",
    re.IGNORECASE,
)


def parse_date(text: str | None) -> date | None:
    if not text:
        return None
    s = re.sub(r"\s+", " ", str(text).strip().rstrip(".,"))
    s = re.sub(r"(?i)\bsept\b", "Sep", s)
    for fmt in _FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    m = DATE_FIND.search(s)
    if m and m.group(0) != s:
        return parse_date(m.group(0))
    return None


def parse_period(text: str | None) -> str | None:
    """'Nov 2026', 'November 2026', '01-Nov-2026 to 30-Nov-2026' -> '2026-11'."""
    if not text:
        return None
    s = str(text)
    m = re.match(r"^\s*(\d{4})-(\d{2})\s*$", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}"
    d = DATE_FIND.search(s)
    if d:
        parsed = parse_date(d.group(0))
        if parsed:
            return f"{parsed.year:04d}-{parsed.month:02d}"
    m = PERIOD_FIND.search(s)
    if m:
        month = _MONTHS[m.group(1).lower()[:3]]
        year = int(m.group(2))
        year = year + 2000 if year < 100 else year
        return f"{year:04d}-{month:02d}"
    return None


def period_label(period: str | None) -> str:
    if not period:
        return "—"
    y, m = period.split("-")
    return datetime(int(y), int(m), 1).strftime("%b %Y")
