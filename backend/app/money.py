"""Money helpers. All amounts are Decimal, never float."""
from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

ZERO = Decimal("0")
CENT = Decimal("0.01")
_CURRENCY = re.compile(r"(?i)(rs\.?|inr|₹|/-)")


def to_dec(value) -> Decimal | None:
    """Parse '1,18,000.00', '₹ 75,638', 28.32 or Decimal into Decimal. None if not a number."""
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(repr(value))
    text = _CURRENCY.sub("", str(value)).replace(",", "").replace(" ", "").strip()
    if text in ("", "-", "."):
        return None
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def q2(value: Decimal) -> Decimal:
    """Round to paise, half-up (how invoices are printed)."""
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def close(a: Decimal | None, b: Decimal | None, tol: Decimal = Decimal("1.00")) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def _group_indian(int_part: str) -> str:
    if len(int_part) <= 3:
        return int_part
    head, tail = int_part[:-3], int_part[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return ",".join(groups + [tail])


def fmt_indian(value: Decimal, decimals: int = 2) -> str:
    """1180000 -> '11,80,000.00' (lakh/crore grouping)."""
    value = Decimal(value).quantize(Decimal(1).scaleb(-decimals), rounding=ROUND_HALF_UP)
    sign = "-" if value < 0 else ""
    int_part, _, frac = f"{abs(value):.{decimals}f}".partition(".")
    out = _group_indian(int_part)
    return f"{sign}{out}.{frac}" if decimals else f"{sign}{out}"


def fmt_western(value: Decimal, decimals: int = 2) -> str:
    """1180000 -> '1,180,000.00'."""
    value = Decimal(value)
    return f"{value:,.{decimals}f}"


def inr(value: Decimal | None, decimals: int = 2) -> str:
    return "—" if value is None else f"₹{fmt_indian(Decimal(value), decimals)}"


_ONES = ("Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen "
         "Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen").split()
_TENS = "Zero Ten Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def _below_1000(n: int) -> str:
    parts = []
    if n >= 100:
        parts.append(f"{_ONES[n // 100]} Hundred")
        n %= 100
    if n >= 20:
        parts.append(_TENS[n // 10] + (f" {_ONES[n % 10]}" if n % 10 else ""))
    elif n:
        parts.append(_ONES[n])
    return " ".join(parts)


def words_indian(value: Decimal) -> str:
    """75638 -> 'Rupees Seventy Five Thousand Six Hundred Thirty Eight Only' (Indian system)."""
    value = q2(Decimal(value))
    rupees = int(value)
    paise = int((value - rupees) * 100)
    if rupees == 0:
        text = "Zero"
    else:
        chunks = []
        for size, name in ((10_000_000, "Crore"), (100_000, "Lakh"), (1000, "Thousand")):
            if rupees >= size:
                chunks.append(f"{_below_1000(rupees // size)} {name}")
                rupees %= size
        if rupees:
            chunks.append(_below_1000(rupees))
        text = " ".join(chunks)
    out = f"Rupees {text}"
    if paise:
        out += f" and {_below_1000(paise)} Paise"
    return out + " Only"
