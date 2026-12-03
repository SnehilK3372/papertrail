"""Oracle reader: returns the ground truth for a corpus file. FOR TESTING ONLY.

Used by the eval to measure the decision logic on its own ("if reading were perfect, are the
decisions right?"), separately from reading accuracy. Never used for real invoices.
"""
from __future__ import annotations

import json

from app.config import EXPECTED_DIR
from app.models import InvoiceExtraction
from app.read.source import SourceDoc


class OracleMiss(LookupError):
    pass


def read(src: SourceDoc) -> InvoiceExtraction:
    path = EXPECTED_DIR / f"{src.path.stem}.json"
    if not path.exists():
        raise OracleMiss(f"no ground truth for {src.path.name}")
    truth = json.loads(path.read_text())["truth"]
    return InvoiceExtraction.model_validate(truth)
