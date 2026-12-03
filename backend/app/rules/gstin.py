"""GSTIN and IFSC rules.

GSTIN = 2-digit state code + 10-char PAN + entity number + 'Z' + check character.
The check character is a Luhn mod-36 checksum over the first 14 characters.
"""
from __future__ import annotations

import re

CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
PATTERN = re.compile(r"^\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]$")
FIND = re.compile(r"(?<![A-Z0-9])\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z](?![A-Z0-9])")
# Loose finder for OCR text: 15 alphanumerics that start with two digit-like characters.
FIND_LOOSE = re.compile(r"(?<![A-Z0-9])[0-9OISBL]{2}[A-Z0-9]{13}(?![A-Z0-9])")

IFSC_PATTERN = re.compile(r"^[A-Z]{4}0[A-Z0-9]{6}$")
IFSC_FIND = re.compile(r"(?<![A-Z0-9])[A-Z]{4}[0O][A-Z0-9]{6}(?![A-Z0-9])")

STATES = {
    "07": "Delhi", "24": "Gujarat", "27": "Maharashtra", "29": "Karnataka",
    "32": "Kerala", "33": "Tamil Nadu", "36": "Telangana",
}


def check_char(first14: str) -> str:
    total, factor = 0, 1
    for ch in first14:
        product = CHARS.index(ch) * factor
        total += product // 36 + product % 36
        factor = 2 if factor == 1 else 1
    return CHARS[(36 - total % 36) % 36]


def make(state_code: str, pan: str, entity: str = "1") -> str:
    first14 = f"{state_code}{pan}{entity}Z"
    return first14 + check_char(first14)


def is_valid(gstin: str | None) -> bool:
    return bool(gstin) and bool(PATTERN.match(gstin)) and check_char(gstin[:14]) == gstin[14]


def state_code(gstin: str | None) -> str | None:
    return gstin[:2] if gstin and len(gstin) >= 2 else None


def pan(gstin: str | None) -> str | None:
    return gstin[2:12] if gstin and len(gstin) >= 12 else None


# Position types: D = digit, A = letter, X = either, Z = literal 'Z'.
_LAYOUT = "DDAAAAADDDDAXZX"
_TO_DIGIT = {"O": "0", "D": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2", "G": "6"}
_TO_ALPHA = {"0": "O", "1": "I", "5": "S", "8": "B", "2": "Z", "6": "G"}


def repair_ocr(candidate: str) -> str | None:
    """Fix common OCR confusions using the known GSTIN layout. Returns a valid GSTIN or None."""
    cand = re.sub(r"[^A-Z0-9]", "", candidate.upper())
    if len(cand) != 15:
        return None
    if is_valid(cand):
        return cand
    fixed = []
    for ch, kind in zip(cand, _LAYOUT):
        if kind == "D":
            ch = _TO_DIGIT.get(ch, ch)
        elif kind == "A":
            ch = _TO_ALPHA.get(ch, ch)
        elif kind == "Z":
            ch = "Z" if ch in "Z2" else ch
        fixed.append(ch)
    out = "".join(fixed)
    if is_valid(out):
        return out
    # Positions 12 and 14 may be a letter or a digit: try the usual look-alike swaps there.
    swaps = {"O": "0", "0": "O", "I": "1", "1": "I", "S": "5", "5": "S", "B": "8", "8": "B"}
    for i in (12, 14):
        if out[i] in swaps:
            alt = out[:i] + swaps[out[i]] + out[i + 1:]
            if is_valid(alt):
                return alt
    both = list(out)
    for i in (12, 14):
        both[i] = swaps.get(both[i], both[i])
    alt = "".join(both)
    return alt if is_valid(alt) else None


def repair_ocr_fuzzy(token: str) -> str | None:
    """Like repair_ocr, but also tries one dropped or one extra character (common OCR errors
    around '1Z'). A candidate is accepted only if the checksum validates, so this cannot invent
    a plausible-looking but wrong GSTIN except with ~1/36 odds per tried variant; we try few."""
    cand = re.sub(r"[^A-Z0-9]", "", token.upper())
    direct = repair_ocr(cand) if len(cand) == 15 else None
    if direct:
        return direct
    variants: list[str] = []
    if len(cand) == 16:
        variants += [cand[:i] + cand[i + 1:] for i in range(10, 16)]   # extra char in the tail
    if len(cand) == 14:
        variants += [cand[:13] + "Z" + cand[13:], cand[:12] + "1" + cand[12:]]  # dropped 'Z' or '1'
    hits = {v for v in (repair_ocr(x) for x in variants) if v}
    return hits.pop() if len(hits) == 1 else None   # ambiguous -> refuse


_LOOSE_ANY = re.compile(r"(?<![A-Z0-9])[0-9OISBL]{2}[A-Z0-9]{12,14}(?![A-Z0-9])")


def find_all(text: str, ocr: bool = False) -> list[str]:
    """All GSTINs in a text, in order of appearance (de-duplicated)."""
    found: list[str] = []
    upper = text.upper()
    for m in FIND.finditer(upper):
        if m.group(0) not in found:
            found.append(m.group(0))
    if ocr:
        for m in _LOOSE_ANY.finditer(upper):
            fixed = repair_ocr_fuzzy(m.group(0))
            if fixed and fixed not in found:
                found.append(fixed)
    return found


def normalize_ifsc(value: str | None) -> str | None:
    if not value:
        return None
    v = re.sub(r"[^A-Z0-9]", "", value.upper())
    if len(v) == 11 and v[4] == "O":
        v = v[:4] + "0" + v[5:]
    return v if IFSC_PATTERN.match(v) else None
