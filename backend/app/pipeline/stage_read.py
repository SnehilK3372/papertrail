"""Stage 1 Intake and Stage 2 Read."""
from __future__ import annotations

from app.config import PAGES_DIR, env
from app.llm.client import LLMClient, LLMError
from app.pipeline.context import Check, RunContext
from app.pipeline.validate import arithmetic_problems
from app.read import llm_reader, offline_reader, oracle_reader
from app.read.source import load, sha256_file
from app.read.verify import verify
from app.store.db import dumps


def intake(ctx: RunContext) -> None:
    ctx.sha256 = ctx.sha256 or sha256_file(ctx.path)
    ctx.conn.execute("UPDATE runs SET file_sha256=? WHERE id=?", (ctx.sha256, ctx.run_id))
    prev = ctx.conn.execute(
        "SELECT id, file_name FROM runs WHERE file_sha256=? AND id != ? ORDER BY id LIMIT 1",
        (ctx.sha256, ctx.run_id)).fetchone()
    if prev:
        ctx.add(Check("DUP-01", "intake", "fail", "Same file seen before",
                      f"This exact file was already processed as run #{prev['id']} ({prev['file_name']}).",
                      {"original_run": prev["id"]}))
        ctx.halted = True
    else:
        ctx.add(Check("DUP-01", "intake", "pass", "New file", f"New file · sha256 {ctx.sha256[:10]}…"))


def _choose_reader(ctx: RunContext) -> str:
    mode = (ctx.options.get("reader") or env("READER", "auto")).lower()
    if mode == "auto":
        return "llm" if LLMClient().available else "offline"
    return mode


def read(ctx: RunContext) -> None:
    src = load(ctx.path)
    ctx.read_path = src.kind
    if src.kind == "scan":
        ctx.events.emit("read", "progress", None,
                        f"No text layer, so OCR · de-skewed {src.skew_degrees[0]:+.1f}° · "
                        f"OCR confidence {src.ocr_confidence:.0f}%")
    else:
        ctx.events.emit("read", "progress", None, "Digital PDF: text layer found")

    buyer_name = ctx.policy.raw["buyer"]["name"]
    buyer_gstin = ctx.policy.buyer_gstin
    mode = _choose_reader(ctx)
    extraction = None

    if mode == "llm":
        client = LLMClient()
        try:
            extraction, result = llm_reader.read(src, client, buyer_name, buyer_gstin)
            ctx.reader = f"llm:{result.provider}/{result.model}" + (" (cached)" if result.from_cache else "")
            ctx.llm_tokens += result.tokens
            for err in result.errors:
                ctx.events.emit("read", "progress", "warn", f"Primary model failed, used fallback: {err[:120]}")
            problems = arithmetic_problems(extraction, ctx.policy)
            if problems:
                ctx.events.emit("read", "progress", "warn", "Maths doesn't reconcile → one targeted re-read: "
                                + "; ".join(problems)[:200])
                repaired, r2 = llm_reader.repair(src, client, buyer_name, buyer_gstin, extraction, problems)
                ctx.llm_tokens += r2.tokens
                if len(arithmetic_problems(repaired, ctx.policy)) < len(problems):
                    extraction = repaired
                    ctx.events.emit("read", "progress", None, "Re-read fixed the discrepancy")
                else:
                    ctx.events.emit("read", "progress", "warn", "Re-read did not change the maths; keeping the "
                                                               "printed values for the checks to judge")
        except (LLMError, ValueError) as exc:   # ValueError: the reply didn't fit the schema
            ctx.events.emit("read", "progress", "warn", f"AI reader unavailable ({str(exc)[:100]}) → built-in reader")
            mode = "offline"

    if mode == "offline":
        extraction = offline_reader.read(src, buyer_gstin)
        ctx.reader = "offline"
    elif mode == "oracle":
        extraction = oracle_reader.read(src)
        ctx.reader = "oracle (ground truth - test mode)"
    if extraction is None:
        raise RuntimeError(f"unknown reader mode {mode!r}")

    ctx.extraction = extraction
    ctx.verification = verify(extraction, src)
    words = [{"t": w.text, "x0": round(w.x0, 1), "x1": round(w.x1, 1), "top": round(w.top, 1),
              "bottom": round(w.bottom, 1), "p": w.page} for w in src.words]
    # Page geometry for highlighting. Scans: keep the de-skewed image, because OCR coordinates refer to it.
    pages = []
    for i, (w, h) in enumerate(src.page_sizes, start=1):
        page = {"n": i, "w": round(w, 1), "h": round(h, 1), "kind": src.kind}
        if src.kind == "scan" and i <= len(src.images):
            PAGES_DIR.mkdir(parents=True, exist_ok=True)
            img_path = PAGES_DIR / f"run{ctx.run_id}_p{i}.png"
            src.images[i - 1].save(img_path)
            page["image"] = img_path.name
            page["skew"] = src.skew_degrees[i - 1] if i <= len(src.skew_degrees) else 0
        pages.append(page)
    ctx.conn.execute(
        "INSERT OR REPLACE INTO extractions (run_id, raw, verification, read_path, reader, model, prompt_version, "
        "source_text, words, pages) VALUES (?,?,?,?,?,?,?,?,?,?)",
        (ctx.run_id, extraction.model_dump_json(), dumps(ctx.verification), src.kind, ctx.reader,
         ctx.reader if mode == "llm" else None, llm_reader.PROMPT_VERSION if mode == "llm" else None,
         src.text, dumps(words), dumps(pages)))
    ctx.conn.execute("UPDATE runs SET read_path=?, reader=?, llm_tokens=? WHERE id=?",
                     (src.kind, ctx.reader, ctx.llm_tokens, ctx.run_id))
