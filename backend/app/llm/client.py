"""Thin, provider-agnostic LLM client: primary + fallback, response cache, token accounting.

Providers are plain HTTPS calls (httpx), so there is no SDK lock-in:
  * Anthropic Messages API - structured output via a forced tool call
  * Google Gemini API      - JSON mode, schema given in the prompt

Configure in .env (see .env.example). With no key configured the pipeline uses the built-in (offline) reader.
LLM_MAX_CALLS_PER_DAY caps paid calls (for a public demo); past the cap, reads fall back to the built-in reader.
"""
from __future__ import annotations

import base64
import hashlib
import json
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx

from app.config import CACHE_DIR, env
from app.llm.schema import EXTRACTION_SCHEMA


class LLMError(RuntimeError):
    pass


@dataclass
class Part:
    kind: str          # "pdf" | "png" | "text"
    data: bytes | str


@dataclass
class LLMResult:
    data: dict
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    from_cache: bool = False
    errors: list[str] = field(default_factory=list)

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


class AnthropicProvider:
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0, transport: httpx.BaseTransport | None = None):
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout, transport

    def _content(self, parts: list[Part], prompt: str) -> list[dict]:
        content = []
        for p in parts:
            if p.kind == "pdf":
                content.append({"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                               "data": base64.b64encode(p.data).decode()}})
            elif p.kind == "png":
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                            "data": base64.b64encode(p.data).decode()}})
            else:
                content.append({"type": "text", "text": str(p.data)})
        content.append({"type": "text", "text": prompt})
        return content

    def call(self, parts: list[Part], prompt: str) -> tuple[dict, int, int]:
        body = {
            "model": self.model, "max_tokens": 4096, "temperature": 0,
            "tools": [{"name": "record_invoice", "description": "Record the fields read from the document.",
                       "input_schema": EXTRACTION_SCHEMA}],
            "tool_choice": {"type": "tool", "name": "record_invoice"},
            "messages": [{"role": "user", "content": self._content(parts, prompt)}],
        }
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            r = client.post(self.url, headers=headers, json=body)
            if r.status_code == 400 and "temperature" in r.text:   # some models fix temperature
                body.pop("temperature")
                r = client.post(self.url, headers=headers, json=body)
        if r.status_code >= 400:
            raise LLMError(f"anthropic HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        block = next((b for b in data.get("content", []) if b.get("type") == "tool_use"), None)
        if block is None:
            raise LLMError("anthropic: no tool_use block in response")
        usage = data.get("usage", {})
        return block["input"], int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


class GeminiProvider:
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float = 60.0, transport: httpx.BaseTransport | None = None):
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout, transport

    def call(self, parts: list[Part], prompt: str) -> tuple[dict, int, int]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent"
        gparts = []
        for p in parts:
            if p.kind in ("pdf", "png"):
                mime = "application/pdf" if p.kind == "pdf" else "image/png"
                gparts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(p.data).decode()}})
            else:
                gparts.append({"text": str(p.data)})
        gparts.append({"text": prompt + "\n\nReturn ONLY a JSON object matching this JSON schema:\n"
                               + json.dumps(EXTRACTION_SCHEMA)})
        body = {"contents": [{"role": "user", "parts": gparts}],
                "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}}
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            r = client.post(url, headers={"x-goog-api-key": self.api_key}, json=body)
        if r.status_code >= 400:
            raise LLMError(f"gemini HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
            parsed = json.loads(text)
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise LLMError(f"gemini: unreadable response ({exc})") from exc
        usage = data.get("usageMetadata", {})
        return parsed, int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0))


def configured_providers() -> list:
    """Primary first. PRIMARY_PROVIDER=anthropic|gemini decides the order."""
    providers = []
    if env("ANTHROPIC_API_KEY"):
        providers.append(AnthropicProvider(env("ANTHROPIC_API_KEY"), env("ANTHROPIC_MODEL", "claude-sonnet-5-5")))
    if env("GEMINI_API_KEY"):
        providers.append(GeminiProvider(env("GEMINI_API_KEY"), env("GEMINI_MODEL", "gemini-3.8-flash")))
    if env("PRIMARY_PROVIDER") == "gemini":
        providers.sort(key=lambda p: p.name != "gemini")
    return providers


def _within_daily_cap(cache_dir: Path) -> bool:
    """Count paid calls per UTC day in a small file next to the cache. No cap unless LLM_MAX_CALLS_PER_DAY is set."""
    cap = int(env("LLM_MAX_CALLS_PER_DAY", "0") or 0)
    if cap <= 0:
        return True
    counter = cache_dir / "calls_today.json"
    today = time.strftime("%Y-%m-%d", time.gmtime())
    try:
        state = json.loads(counter.read_text())
    except (OSError, ValueError):
        state = {}
    used = state.get("count", 0) if state.get("day") == today else 0
    if used >= cap:
        return False
    counter.parent.mkdir(parents=True, exist_ok=True)
    counter.write_text(json.dumps({"day": today, "count": used + 1}))
    return True


class LLMClient:
    def __init__(self, providers: list | None = None, cache_dir: Path | None = None, replay_only: bool = False):
        self.providers = configured_providers() if providers is None else providers
        self.cache_dir = cache_dir or CACHE_DIR / "llm"
        self.replay_only = replay_only or env("REPLAY_EXTRACTION") == "1"

    @property
    def available(self) -> bool:
        return bool(self.providers) or self.replay_only

    def _key(self, cache_key: str, provider, prompt: str) -> Path:
        h = hashlib.sha256(f"{cache_key}|{provider.name}|{provider.model}|{prompt}".encode()).hexdigest()[:24]
        return self.cache_dir / f"{h}.json"

    def extract(self, parts: list[Part], prompt: str, cache_key: str) -> LLMResult:
        errors: list[str] = []
        for provider in self.providers:
            path = self._key(cache_key, provider, prompt)
            if path.exists():
                cached = json.loads(path.read_text())
                return LLMResult(data=cached["data"], provider=provider.name, model=provider.model,
                                 input_tokens=cached.get("in", 0), output_tokens=cached.get("out", 0),
                                 from_cache=True, errors=errors)
            if self.replay_only:
                continue
            if not _within_daily_cap(self.cache_dir):
                errors.append("daily AI read limit reached (LLM_MAX_CALLS_PER_DAY)")
                break
            start = time.monotonic()
            try:
                data, tin, tout = provider.call(parts, prompt)
            except (httpx.HTTPError, LLMError) as exc:
                errors.append(f"{provider.name}: {exc}")
                continue
            latency = int((time.monotonic() - start) * 1000)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"data": data, "in": tin, "out": tout}))
            return LLMResult(data=data, provider=provider.name, model=provider.model, input_tokens=tin,
                             output_tokens=tout, latency_ms=latency, errors=errors)
        raise LLMError("; ".join(errors) or "no LLM provider configured")
