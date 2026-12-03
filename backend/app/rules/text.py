"""Text normalisation and fuzzy similarity for item descriptions and vendor names."""
from __future__ import annotations

import re

from rapidfuzz import fuzz

_STOP = {"the", "of", "and", "with", "for", "as", "per", "a", "an", "in", "inch", "nos", "no",
         "pcs", "pc", "qty", "item"}


def norm(text: str | None) -> str:
    s = (text or "").lower()
    s = s.replace("×", "x").replace("–", "-").replace("—", "-").replace("\"", " inch ")
    s = re.sub(r"(\d)\s*x\s*(\d)", r"\1x\2", s)          # 18 x 12 -> 18x12
    s = re.sub(r"(\d)\s+(mm|gb|cm|m|kg|gsm|tb)\b", r"\1\2", s)  # 48 mm -> 48mm
    s = re.sub(r"[^a-z0-9x.\s]", " ", s)
    words = []
    for w in s.split():
        w = w.strip(".")
        if not w or w in _STOP:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]                                    # chairs -> chair
        words.append(w)
    return " ".join(words)


def similarity(a: str | None, b: str | None) -> float:
    """0..1. Token-set ratio is order-insensitive and tolerant of extra words."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return 0.0
    set_ratio = fuzz.token_set_ratio(na, nb) / 100.0
    sort_ratio = fuzz.token_sort_ratio(na, nb) / 100.0
    return round(0.7 * set_ratio + 0.3 * sort_ratio, 4)


def name_similarity(a: str | None, b: str | None) -> float:
    clean = lambda s: re.sub(r"\b(pvt|private|ltd|limited|llp|co|company|inc)\b\.?", " ",
                             (s or "").lower())
    return fuzz.token_set_ratio(clean(a), clean(b)) / 100.0
