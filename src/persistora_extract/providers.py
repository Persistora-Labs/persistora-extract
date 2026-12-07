"""AI provider adapters using plain HTTP (httpx); no vendor SDKs are required.

Every adapter exposes ``generate_json(system, user, json_schema) -> ProviderResponse`` and
uses the provider's native structured-output mechanism:

* OpenAI / OpenAI-compatible: ``response_format`` with ``json_schema`` (falls back to
  ``json_object`` if a compatible server rejects schemas).
* Anthropic: a single forced tool whose ``input_schema`` is the output schema. The tool is
  never executed; its input *is* the extraction result.
* Gemini: ``responseMimeType: application/json`` plus ``responseJsonSchema``.
* Ollama: the ``format`` parameter with a JSON schema.

Security: in local-only mode the HTTP client refuses any non-local host (see
``security.network``), API keys are only read from server-side settings, and error
messages are redacted before they leave this module.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings
from .errors import InvalidRequest, LocalOnlyViolation, ProviderError, ProviderNotConfigured
from .security.network import is_local_url, make_http_client
from .security.redact import redact

# Published list prices in USD per 1M tokens (input, output), read 2026-12-05 from the
# providers' pricing pages (see docs/UNIT_ECONOMICS.md). Used only for *estimates*.
PRICE_PER_MTOK: dict[str, tuple[float, float]] = {
    "gpt-6-luna": (0.10, 0.50),
    "gpt-6.1-terra": (1.00, 5.00),
    "gpt-6.2-sol": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.1-flash-lite": (0.25, 1.50),
}

PROVIDERS = ("ollama", "openai_compatible", "openai", "anthropic", "gemini")
LOCAL_PROVIDERS = ("ollama", "openai_compatible")
CLOUD_PROVIDERS = ("openai", "anthropic", "gemini")
# Providers whose request URL contains the model name (Gemini: /v1beta/models/{model}:generateContent).
MODEL_IN_URL_PROVIDERS = ("gemini",)
_URL_SAFE_MODEL = re.compile(r"^[A-Za-z0-9._:/-]{1,128}$")


def check_model_name(provider: str, model: str) -> None:
    """Refuse model names that could change the request URL of providers that put them in the path."""
    if provider not in MODEL_IN_URL_PROVIDERS:
        return
    if not _URL_SAFE_MODEL.match(model) or ".." in model:
        raise InvalidRequest(
            f"Invalid model name for provider '{provider}': use letters, digits and . _ : / - only",
            details={"field": "model"},
        )


@dataclass
class ProviderResponse:
    data: dict[str, Any]
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    raw_text: str | None = None
    latency_ms: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def estimated_cost_usd(self) -> float | None:
        price = PRICE_PER_MTOK.get(self.model)
        if price is None or self.input_tokens is None or self.output_tokens is None:
            return None
        return round(self.input_tokens / 1e6 * price[0] + self.output_tokens / 1e6 * price[1], 6)


def _parse_json_text(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ProviderError("Model response did not contain a JSON object")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as exc:
        raise ProviderError("Model returned invalid JSON") from exc
    if not isinstance(value, dict):
        raise ProviderError("Model returned JSON that is not an object")
    return value


class BaseProvider:
    name = "base"
    is_cloud = False

    def __init__(
        self,
        *,
        model: str,
        base_url: str,
        api_key: str | None,
        settings: Settings,
        transport: httpx.BaseTransport | None = None,
    ):
        check_model_name(self.name, model)
        self.model = model
        self.base_url = base_url.rstrip("/")
        self._api_key = api_key
        self.settings = settings
        self.local_only = settings.local_only
        self.max_retries = settings.provider_max_retries
        self.client = make_http_client(
            local_only=settings.local_only, timeout=settings.provider_timeout_seconds, transport=transport
        )

    # -- http helpers -----------------------------------------------------------------------
    def _redact(self, text: str) -> str:
        return redact(text, [self._api_key] if self._api_key else None)

    def _post(self, url: str, payload: dict, headers: dict[str, str]) -> dict:
        attempt = 0
        while True:
            attempt += 1
            try:
                resp = self.client.post(url, json=payload, headers=headers)
            except LocalOnlyViolation:
                raise
            except httpx.TimeoutException as exc:
                if attempt <= self.max_retries:
                    time.sleep(min(2**attempt, 8) * 0.25)
                    continue
                raise ProviderError(f"{self.name}: request timed out", retryable=True) from exc
            except httpx.HTTPError as exc:
                if attempt <= self.max_retries:
                    time.sleep(min(2**attempt, 8) * 0.25)
                    continue
                raise ProviderError(
                    f"{self.name}: connection failed ({type(exc).__name__})", retryable=True
                ) from exc
            if resp.status_code == 429 or resp.status_code >= 500:
                if attempt <= self.max_retries:
                    retry_after = resp.headers.get("retry-after")
                    delay = float(retry_after) if retry_after and retry_after.isdigit() else 0.5 * 2**attempt
                    time.sleep(min(delay, 10))
                    continue
                raise ProviderError(
                    f"{self.name}: HTTP {resp.status_code}: {self._redact(resp.text[:300])}", retryable=True
                )
            if resp.status_code >= 400:
                raise ProviderError(f"{self.name}: HTTP {resp.status_code}: {self._redact(resp.text[:300])}")
            try:
                return resp.json()
            except ValueError as exc:
                raise ProviderError(f"{self.name}: response was not JSON") from exc

    def generate_json(self, system: str, user: str, schema: dict) -> ProviderResponse:  # pragma: no cover
        raise NotImplementedError

    def health(self) -> dict[str, Any]:
        return {"provider": self.name, "model": self.model, "base_url": self.base_url}

    def close(self) -> None:
        self.client.close()


class OpenAICompatibleProvider(BaseProvider):
    name = "openai_compatible"

    def _headers(self) -> dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self._api_key:
            h["Authorization"] = f"Bearer {self._api_key}"
        return h

    def generate_json(self, system: str, user: str, schema: dict) -> ProviderResponse:
        started = time.perf_counter()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "extraction", "schema": schema, "strict": False},
            },
        }
        if self.name != "openai":
            payload["temperature"] = 0
        url = f"{self.base_url}/chat/completions"
        try:
            body = self._post(url, payload, self._headers())
        except ProviderError as exc:
            if self.name == "openai_compatible" and "HTTP 400" in exc.message:
                payload["response_format"] = {"type": "json_object"}
                body = self._post(url, payload, self._headers())
            else:
                raise
        try:
            message = body["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{self.name}: unexpected response shape") from exc
        if message.get("refusal"):
            raise ProviderError(f"{self.name}: model refused: {str(message['refusal'])[:200]}")
        text = message.get("content") or ""
        usage = body.get("usage") or {}
        return ProviderResponse(
            data=_parse_json_text(text),
            model=body.get("model") or self.model,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            raw_text=text,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class OpenAIProvider(OpenAICompatibleProvider):
    name = "openai"
    is_cloud = True


class AnthropicProvider(BaseProvider):
    name = "anthropic"
    is_cloud = True

    def generate_json(self, system: str, user: str, schema: dict) -> ProviderResponse:
        started = time.perf_counter()
        payload = {
            "model": self.model,
            "max_tokens": 8192,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
            "tools": [
                {
                    "name": "record_extraction",
                    "description": "Record the extracted fields. This tool only stores data; it has no side effects.",
                    "input_schema": schema,
                }
            ],
            "tool_choice": {"type": "tool", "name": "record_extraction"},
        }
        headers = {
            "x-api-key": self._api_key or "",
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }
        body = self._post(f"{self.base_url}/v1/messages", payload, headers)
        blocks = body.get("content") or []
        tool_input = next((b.get("input") for b in blocks if b.get("type") == "tool_use"), None)
        if not isinstance(tool_input, dict):
            text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
            tool_input = _parse_json_text(text)
        usage = body.get("usage") or {}
        return ProviderResponse(
            data=tool_input,
            model=body.get("model") or self.model,
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class GeminiProvider(BaseProvider):
    name = "gemini"
    is_cloud = True

    def generate_json(self, system: str, user: str, schema: dict) -> ProviderResponse:
        started = time.perf_counter()
        payload: dict[str, Any] = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0,
                "responseMimeType": "application/json",
                "responseJsonSchema": schema,
            },
        }
        headers = {"x-goog-api-key": self._api_key or "", "Content-Type": "application/json"}
        url = f"{self.base_url}/v1beta/models/{self.model}:generateContent"
        try:
            body = self._post(url, payload, headers)
        except ProviderError as exc:
            if "HTTP 400" not in exc.message:
                raise
            # Older models reject responseJsonSchema: keep JSON mode, schema stays in the prompt.
            payload["generationConfig"].pop("responseJsonSchema", None)
            body = self._post(url, payload, headers)
        try:
            parts = body["candidates"][0]["content"]["parts"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError("gemini: response had no candidates (possibly blocked)") from exc
        text = "".join(p.get("text", "") for p in parts)
        usage = body.get("usageMetadata") or {}
        return ProviderResponse(
            data=_parse_json_text(text),
            model=self.model,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
            raw_text=text,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


class OllamaProvider(BaseProvider):
    name = "ollama"

    def generate_json(self, system: str, user: str, schema: dict) -> ProviderResponse:
        started = time.perf_counter()
        payload = {
            "model": self.model,
            "stream": False,
            "format": schema,
            "options": {"temperature": 0},
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        }
        body = self._post(f"{self.base_url}/api/chat", payload, {"Content-Type": "application/json"})
        text = (body.get("message") or {}).get("content") or ""
        return ProviderResponse(
            data=_parse_json_text(text),
            model=body.get("model") or self.model,
            input_tokens=body.get("prompt_eval_count"),
            output_tokens=body.get("eval_count"),
            raw_text=text,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )


def provider_status(settings: Settings) -> list[dict[str, Any]]:
    """Describe which providers are usable, without revealing secrets."""
    rows = []
    for name in PROVIDERS:
        configured, base_url, model = _config_for(name, settings)
        blocked = None
        if configured and settings.local_only and not is_local_url(base_url):
            blocked = "local_only_mode"
        rows.append(
            {
                "name": name,
                "kind": "cloud" if name in CLOUD_PROVIDERS else "local",
                "configured": configured,
                "available": configured and blocked is None,
                "blocked_reason": blocked,
                "model": model,
                "base_url": base_url if name in LOCAL_PROVIDERS else None,
            }
        )
    return rows


def _config_for(name: str, s: Settings) -> tuple[bool, str, str | None]:
    if name == "ollama":
        return bool(s.ollama_base_url), s.ollama_base_url, s.ollama_model
    if name == "openai_compatible":
        return (
            bool(s.openai_compatible_base_url),
            s.openai_compatible_base_url or "",
            s.openai_compatible_model,
        )
    if name == "openai":
        return s.openai_api_key is not None, s.openai_base_url, s.openai_model
    if name == "anthropic":
        return s.anthropic_api_key is not None, s.anthropic_base_url, s.anthropic_model
    if name == "gemini":
        return s.gemini_api_key is not None, s.gemini_base_url, s.gemini_model
    return False, "", None


def get_provider(
    name: str, settings: Settings, *, model: str | None = None, transport: httpx.BaseTransport | None = None
) -> BaseProvider:
    if name not in PROVIDERS:
        raise ProviderNotConfigured(f"Unknown provider '{name}'", details={"available": list(PROVIDERS)})
    configured, base_url, default_model = _config_for(name, settings)
    if not configured:
        raise ProviderNotConfigured(
            f"Provider '{name}' is not configured. Set the PERSISTORA_{name.upper()}_* environment variables."
        )
    if settings.local_only and not is_local_url(base_url):
        raise LocalOnlyViolation(
            f"Provider '{name}' points to a non-local endpoint and local-only mode is on. "
            "Set PERSISTORA_LOCAL_ONLY=false to explicitly allow sending documents to it."
        )
    chosen_model = model or default_model
    if not chosen_model:
        raise ProviderNotConfigured(f"No model configured for provider '{name}'")
    key_map = {
        "openai": settings.openai_api_key,
        "anthropic": settings.anthropic_api_key,
        "gemini": settings.gemini_api_key,
        "openai_compatible": settings.openai_compatible_api_key,
    }
    secret = key_map.get(name)
    api_key = secret.get_secret_value() if secret is not None else None
    cls = {
        "ollama": OllamaProvider,
        "openai_compatible": OpenAICompatibleProvider,
        "openai": OpenAIProvider,
        "anthropic": AnthropicProvider,
        "gemini": GeminiProvider,
    }[name]
    return cls(model=chosen_model, base_url=base_url, api_key=api_key, settings=settings, transport=transport)
