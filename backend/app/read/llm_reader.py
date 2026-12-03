"""LLM reader: the primary reader when an API key is configured.

digital PDFs -> the PDF itself + its text layer (so exact characters are available)
scans        -> the de-skewed page images
One targeted repair call is allowed when the invoice maths doesn't reconcile.
"""
from __future__ import annotations

import io
import json

from app.config import PROMPT_DIR
from app.llm.client import LLMClient, LLMResult, Part
from app.models import InvoiceExtraction
from app.read.source import SourceDoc

PROMPT_VERSION = "extract_v1"


def _prompt(buyer_name: str, buyer_gstin: str) -> str:
    text = (PROMPT_DIR / f"{PROMPT_VERSION}.md").read_text()
    return text.replace("{buyer_name}", buyer_name).replace("{buyer_gstin}", buyer_gstin)


def _parts(src: SourceDoc) -> list[Part]:
    if src.kind == "digital":
        return [Part("pdf", src.path.read_bytes()),
                Part("text", "TEXT LAYER OF THE PDF (use it for exact characters):\n" + src.text[:12000])]
    parts = []
    for img in src.images:
        img = img.copy()
        img.thumbnail((2000, 2000))
        buf = io.BytesIO()
        img.save(buf, "PNG")
        parts.append(Part("png", buf.getvalue()))
    return parts


def _to_extraction(data: dict) -> InvoiceExtraction:
    data = dict(data)
    data["evidence"] = [e for e in (data.get("evidence") or []) if isinstance(e, dict) and e.get("quote")]
    return InvoiceExtraction.model_validate(data)


def read(src: SourceDoc, client: LLMClient, buyer_name: str, buyer_gstin: str) -> tuple[InvoiceExtraction, LLMResult]:
    prompt = _prompt(buyer_name, buyer_gstin)
    result = client.extract(_parts(src), prompt, cache_key=f"{src.sha256}|{PROMPT_VERSION}")
    return _to_extraction(result.data), result


def repair(src: SourceDoc, client: LLMClient, buyer_name: str, buyer_gstin: str, previous: InvoiceExtraction,
           problems: list[str]) -> tuple[InvoiceExtraction, LLMResult]:
    prompt = (_prompt(buyer_name, buyer_gstin)
              + "\n\nA previous reading of this document failed these arithmetic checks:\n- "
              + "\n- ".join(problems)
              + "\nRe-read the relevant rows and the totals block carefully and return the corrected, complete "
                "extraction. If the document itself is wrong, keep the printed values.\n\nPrevious reading:\n"
              + json.dumps(previous.model_dump(mode="json", exclude={"evidence"}))[:6000])
    result = client.extract(_parts(src), prompt, cache_key=f"{src.sha256}|{PROMPT_VERSION}|repair")
    return _to_extraction(result.data), result
