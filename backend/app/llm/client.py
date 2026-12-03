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


RETRYABLE = {408, 429, 500, 502, 503, 504, 529}   # busy / overloaded / timeouts: worth one quick retry
TIMEOUT = float(env("LLM_TIMEOUT_S", "20"))      # one slow call must not stall the queue for a minute


def _post(client: httpx.Client, url: str, *, headers: dict, json_body: dict, label: str) -> httpx.Response:
    """POST with one short retry on a busy or overloaded provider. A timeout is not retried: it raises LLMError
    at once, so the caller can move on to the next model or reader."""
    for attempt in (1, 2):
        try:
            r = client.post(url, headers=headers, json=json_body)
        except httpx.TimeoutException as exc:
            raise LLMError(f"{label}: timed out after {client.timeout.read or TIMEOUT:g} s") from exc
        if r.status_code in RETRYABLE and attempt == 1:
            time.sleep(1.5)
            continue
        return r
    raise LLMError(f"{label}: no response")


class AnthropicProvider:
    name = "anthropic"
    url = "https://api.anthropic.com/v1/messages"

    def __init__(self, api_key: str, model: str, timeout: float | None = None, transport: httpx.BaseTransport | None = None):
        self.api_key, self.model, self.timeout, self.transport = api_key, model, timeout or TIMEOUT, transport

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
            r = _post(client, self.url, headers=headers, json_body=body, label="anthropic")
            if r.status_code == 400 and "temperature" in r.text:   # some models fix temperature
                body.pop("temperature")
                r = _post(client, self.url, headers=headers, json_body=body, label="anthropic")
        if r.status_code >= 400:
            raise LLMError(f"anthropic HTTP {r.status_code}: {r.text[:300]}")
        data = r.json()
        block = next((b for b in data.get("content", []) if b.get("type") == "tool_use"), None)
        if block is None:
            raise LLMError("anthropic: no tool_use block in response")
        usage = data.get("usage", {})
        return block["input"], int(usage.get("input_tokens", 0)), int(usage.get("output_tokens", 0))


class GeminiProvider:
    """GEMINI_MODEL may list several models, comma-separated: when one is overloaded (503/429) or times out,
    the next one is tried. The model that answered is recorded on the run."""
    name = "gemini"

    def __init__(self, api_key: str, model: str, timeout: float | None = None, transport: httpx.BaseTransport | None = None):
        self.models = [m.strip() for m in model.split(",") if m.strip()]
        self.model = self.models[0]
        self.api_key, self.timeout, self.transport = api_key, timeout or TIMEOUT, transport

    def call(self, parts: list[Part], prompt: str) -> tuple[dict, int, int]:
        gparts = []
        for p in parts:
            if p.kind in ("pdf", "png"):
                mime = "application/pdf" if p.kind == "pdf" else "image/png"
                gparts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(p.data).decode()}})
            else:
                gparts.append({"text": str(p.data)})
        gparts.append({"text": prompt + "\n\nReturn ONLY a JSON object matching this JSON schema:\n"
                               + json.dumps(EXTRACTION_SCHEMA)})
        config = {"temperature": 0, "responseMimeType": "application/json"}
        # Gemini 3 models think before answering by default, which can take longer than the timeout. Reading an
        # invoice into JSON needs little reasoning, so thinking is turned down (GEMINI_THINKING: minimal|low|medium|high).
        thinking = (env("GEMINI_THINKING", "low") or "").lower()
        if thinking and thinking != "default":
            config["thinkingConfig"] = {"thinkingLevel": thinking}
        body = {"contents": [{"role": "user", "parts": gparts}], "generationConfig": config}
        errors = []
        with httpx.Client(timeout=self.timeout, transport=self.transport) as client:
            for model in self.models:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
                try:
                    r = _post(client, url, headers={"x-goog-api-key": self.api_key}, json_body=body, label=f"gemini {model}")
                except LLMError as exc:
                    errors.append(str(exc))
                    continue
                if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in config:
                    config.pop("thinkingConfig")      # an older model that doesn't take a thinking level
                    r = _post(client, url, headers={"x-goog-api-key": self.api_key}, json_body=body, label=f"gemini {model}")
                if r.status_code in RETRYABLE:       # still busy after the retry: try the next model
                    errors.append(f"gemini {model} HTTP {r.status_code}")
                    continue
                if r.status_code >= 400:
                    raise LLMError(f"gemini {model} HTTP {r.status_code}: {r.text[:300]}")
                data = r.json()
                try:
                    text = data["candidates"][0]["content"]["parts"][0]["text"]
                    parsed = json.loads(text)
                except (KeyError, IndexError, json.JSONDecodeError) as exc:
                    raise LLMError(f"gemini: unreadable response ({exc})") from exc
                self.model = model
                usage = data.get("usageMetadata", {})
                return parsed, int(usage.get("promptTokenCount", 0)), int(usage.get("candidatesTokenCount", 0))
        raise LLMError("; ".join(errors) or "gemini: no model answered")


def configured_providers() -> list:
    """Primary first. PRIMARY_PROVIDER=anthropic|gemini decides the order."""
    providers = []
    if env("ANTHROPIC_API_KEY"):
        providers.append(AnthropicProvider(env("ANTHROPIC_API_KEY"), env("ANTHROPIC_MODEL", "claude-sonnet-5-5")))
    if env("GEMINI_API_KEY"):
        providers.append(GeminiProvider(env("GEMINI_API_KEY"), env("GEMINI_MODEL", "gemini-3.8-flash,gemini-3.5-flash-lite")))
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
        model_id = ",".join(getattr(provider, "models", [provider.model]))   # stable even when a fallback model answers
        h = hashlib.sha256(f"{cache_key}|{provider.name}|{model_id}|{prompt}".encode()).hexdigest()[:24]
        return self.cache_dir / f"{h}.json"

    def extract(self, parts: list[Part], prompt: str, cache_key: str) -> LLMResult:
        errors: list[str] = []
        for provider in self.providers:
            path = self._key(cache_key, provider, prompt)
            if path.exists():
                cached = json.loads(path.read_text())
                return LLMResult(data=cached["data"], provider=provider.name, model=cached.get("model", provider.model),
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
            path.write_text(json.dumps({"data": data, "in": tin, "out": tout, "model": provider.model}))
            return LLMResult(data=data, provider=provider.name, model=provider.model, input_tokens=tin,
                             output_tokens=tout, latency_ms=latency, errors=errors)
        raise LLMError("; ".join(errors) or "no LLM provider configured")
