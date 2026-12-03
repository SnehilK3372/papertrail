"""LLM path, tested against mocked HTTP APIs (no key or network needed)."""
import json

import httpx
import pytest

from app.config import EXPECTED_DIR
from app.llm.client import AnthropicProvider, GeminiProvider, LLMClient, LLMError, Part
from app.pipeline import stage_read
from app.pipeline.runner import process
from conftest import invoice


def truth_with_evidence(name: str) -> dict:
    truth = json.loads((EXPECTED_DIR / f"{name}.json").read_text())["truth"]
    evidence = [{"field": "total", "quote": truth["total"]}]
    return {**truth, "evidence": evidence}


def anthropic_transport(payload_fn, calls):
    def handler(request: httpx.Request):
        calls.append(json.loads(request.content))
        assert request.headers["x-api-key"] == "test-key"
        assert request.headers["anthropic-version"] == "2023-06-01"
        return httpx.Response(200, json={
            "content": [{"type": "tool_use", "name": "record_invoice", "input": payload_fn(len(calls))}],
            "usage": {"input_tokens": 1200, "output_tokens": 300}})
    return httpx.MockTransport(handler)


def test_anthropic_request_shape_and_parsing(tmp_path):
    calls = []
    p = AnthropicProvider("test-key", "claude-test", transport=anthropic_transport(lambda n: {"total": 1}, calls))
    client = LLMClient(providers=[p], cache_dir=tmp_path)
    r = client.extract([Part("pdf", b"%PDF-1.4"), Part("text", "hello")], "prompt", cache_key="k")
    body = calls[0]
    assert body["tool_choice"] == {"type": "tool", "name": "record_invoice"}
    assert body["messages"][0]["content"][0]["type"] == "document"
    assert r.data == {"total": 1} and r.tokens == 1500 and not r.from_cache


def test_cache_hit_skips_the_api(tmp_path):
    calls = []
    p = AnthropicProvider("test-key", "m", transport=anthropic_transport(lambda n: {"total": n}, calls))
    client = LLMClient(providers=[p], cache_dir=tmp_path)
    client.extract([Part("text", "x")], "prompt", cache_key="same")
    again = client.extract([Part("text", "x")], "prompt", cache_key="same")
    assert len(calls) == 1 and again.from_cache


def test_fallback_to_second_provider(tmp_path):
    down = httpx.MockTransport(lambda req: httpx.Response(529, text="overloaded"))
    gem = httpx.MockTransport(lambda req: httpx.Response(200, json={
        "candidates": [{"content": {"parts": [{"text": json.dumps({"total": 42})}]}}],
        "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5}}))
    client = LLMClient(providers=[AnthropicProvider("k", "m", transport=down), GeminiProvider("k", "g", transport=gem)],
                       cache_dir=tmp_path)
    r = client.extract([Part("text", "x")], "p", cache_key="c")
    assert r.provider == "gemini" and r.data == {"total": 42} and "529" in r.errors[0]


def test_all_providers_down_raises(tmp_path):
    down = httpx.MockTransport(lambda req: httpx.Response(500, text="boom"))
    with pytest.raises(LLMError):
        LLMClient(providers=[AnthropicProvider("k", "m", transport=down)], cache_dir=tmp_path).extract(
            [Part("text", "x")], "p", cache_key="c")


def _use_fake_llm(monkeypatch, tmp_path, payload_fn, calls):
    provider = AnthropicProvider("test-key", "claude-test", transport=anthropic_transport(payload_fn, calls))
    monkeypatch.setattr(stage_read, "LLMClient", lambda: LLMClient(providers=[provider], cache_dir=tmp_path / "llm"))
    monkeypatch.setattr("app.read.llm_reader.LLMClient", LLMClient, raising=False)


def test_pipeline_with_llm_reader(db, tmp_path, monkeypatch):
    calls = []
    _use_fake_llm(monkeypatch, tmp_path, lambda n: truth_with_evidence("01_happy_apex"), calls)
    r = process(invoice("01_happy_apex"), conn=db, reader="llm")
    reader = db.execute("SELECT reader FROM runs WHERE id=?", (r["run_id"],)).fetchone()[0]
    assert r["decision"] == "APPROVED" and reader.startswith("llm:anthropic/claude-test") and len(calls) == 1


def test_llm_repair_loop_fixes_a_misread_total(db, tmp_path, monkeypatch):
    """First answer has a wrong total; maths fails; ONE targeted re-read is asked for and used."""
    def payload(n):
        data = truth_with_evidence("01_happy_apex")
        if n == 1:
            data["total"] = "75368.00"   # digits transposed
        return data
    calls = []
    _use_fake_llm(monkeypatch, tmp_path, payload, calls)
    r = process(invoice("01_happy_apex"), conn=db, reader="llm")
    assert len(calls) == 2 and "failed these arithmetic checks" in calls[1]["messages"][0]["content"][-1]["text"]
    assert r["decision"] == "APPROVED"


def test_llm_value_not_on_page_is_flagged(db, tmp_path, monkeypatch):
    """A hallucinated bank account (not in the PDF text) is unverified -> RSK/DOC-05 flags, never silent."""
    def payload(n):
        data = truth_with_evidence("01_happy_apex")
        data["bank_account_number"] = "99999999999999"
        return data
    _use_fake_llm(monkeypatch, tmp_path, payload, [])
    r = process(invoice("01_happy_apex"), conn=db, reader="llm")
    codes = {x["code"] for x in r["reasons"]}
    assert r["decision"] != "APPROVED" and {"DOC-05", "RSK-01"} <= codes


def test_llm_outage_falls_back_to_offline_reader(db, tmp_path, monkeypatch):
    down = AnthropicProvider("k", "m", transport=httpx.MockTransport(lambda req: httpx.Response(500, text="x")))
    monkeypatch.setattr(stage_read, "LLMClient", lambda: LLMClient(providers=[down], cache_dir=tmp_path / "llm"))
    r = process(invoice("01_happy_apex"), conn=db, reader="llm")
    reader = db.execute("SELECT reader FROM runs WHERE id=?", (r["run_id"],)).fetchone()[0]
    assert reader == "offline" and r["decision"] == "APPROVED"


def test_gemini_moves_to_the_next_model_when_one_is_overloaded(tmp_path, monkeypatch):
    monkeypatch.setattr("app.llm.client.time.sleep", lambda s: None)
    seen = []

    def handler(req: httpx.Request):
        model = req.url.path.split("/models/")[1].split(":")[0]
        seen.append(model)
        if model == "busy-model":
            return httpx.Response(503, json={"error": {"code": 503, "message": "This model is currently experiencing high demand"}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps({"total": 7})}]}}],
                                         "usageMetadata": {}})

    p = GeminiProvider("k", "busy-model, spare-model", transport=httpx.MockTransport(handler))
    r = LLMClient(providers=[p], cache_dir=tmp_path).extract([Part("text", "x")], "p", cache_key="c")
    assert seen == ["busy-model", "busy-model", "spare-model"]      # one retry, then the next model
    assert r.data == {"total": 7} and r.model == "spare-model"


def test_gemini_timeout_moves_on_without_waiting_twice(tmp_path):
    seen = []

    def handler(req: httpx.Request):
        model = req.url.path.split("/models/")[1].split(":")[0]
        seen.append(model)
        if model == "slow-model":
            raise httpx.ReadTimeout("slow", request=req)
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps({"total": 8})}]}}],
                                         "usageMetadata": {}})

    p = GeminiProvider("k", "slow-model,spare-model", transport=httpx.MockTransport(handler))
    r = LLMClient(providers=[p], cache_dir=tmp_path).extract([Part("text", "x")], "p", cache_key="c")
    assert seen == ["slow-model", "spare-model"] and r.data == {"total": 8}


def test_gemini_turns_thinking_down_and_copes_with_models_that_refuse_it(tmp_path):
    bodies = []

    def handler(req: httpx.Request):
        body = json.loads(req.content)
        bodies.append(body)
        if "thinkingConfig" in body["generationConfig"]:
            return httpx.Response(400, json={"error": {"message": "Thinking level is not supported for this model."}})
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": json.dumps({"total": 9})}]}}],
                                         "usageMetadata": {}})

    p = GeminiProvider("k", "old-model", transport=httpx.MockTransport(handler))
    r = LLMClient(providers=[p], cache_dir=tmp_path).extract([Part("text", "x")], "p", cache_key="c")
    assert bodies[0]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "low"}
    assert "thinkingConfig" not in bodies[1]["generationConfig"] and r.data == {"total": 9}
