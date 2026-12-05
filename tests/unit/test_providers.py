"""Provider adapters are tested against deterministic fake HTTP transports (no paid APIs)."""

import json

import httpx
import pytest

from persistora_extract.config import Settings
from persistora_extract.errors import LocalOnlyViolation, ProviderError, ProviderNotConfigured
from persistora_extract.extraction.llm import SYSTEM_PROMPT, build_output_schema, extract_with_llm
from persistora_extract.pipeline import parse_document
from persistora_extract.providers import get_provider, provider_status
from tests.conftest import load_fixture

SCHEMA = {"type": "object", "properties": {"invoice_number": {"type": "string"}, "total": {"type": "number"}}}
ENVELOPE = {
    "data": {"invoice_number": "INV-1", "total": 12.5},
    "evidence": [{"path": "total", "page": 1, "quote": "Total 12.50"}],
}


def recorder(responder):
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return responder(request, len(calls))

    return calls, httpx.MockTransport(handler)


def cloud_settings(**kw) -> Settings:
    base = dict(
        local_only=False,
        openai_api_key="sk-test-openai-key-123456789",
        anthropic_api_key="sk-ant-test-key-123456789",
        gemini_api_key="AIzaTESTKEY12345678901234567890123",
        provider_max_retries=2,
        _env_file=None,
    )
    base.update(kw)
    return Settings(**base)


def test_openai_uses_json_schema_response_format():
    calls, transport = recorder(
        lambda req, n: httpx.Response(
            200,
            json={
                "model": "gpt-6-luna",
                "choices": [{"message": {"content": json.dumps(ENVELOPE)}}],
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
            },
        )
    )
    p = get_provider("openai", cloud_settings(), transport=transport)
    resp = p.generate_json("sys", "user", build_output_schema(SCHEMA))
    body = json.loads(calls[0].content)
    assert calls[0].url == "https://api.openai.com/v1/chat/completions"
    assert calls[0].headers["authorization"] == "Bearer sk-test-openai-key-123456789"
    assert body["response_format"]["type"] == "json_schema"
    assert body["model"] == "gpt-6-luna"
    assert resp.data == ENVELOPE and resp.input_tokens == 100
    assert resp.estimated_cost_usd() == pytest.approx(100 / 1e6 * 0.10 + 20 / 1e6 * 0.50)


def test_anthropic_forces_single_output_tool():
    calls, transport = recorder(
        lambda req, n: httpx.Response(
            200,
            json={
                "model": "claude-haiku-5-5",
                "content": [{"type": "tool_use", "name": "record_extraction", "input": ENVELOPE}],
                "usage": {"input_tokens": 50, "output_tokens": 10},
            },
        )
    )
    p = get_provider("anthropic", cloud_settings(), transport=transport)
    resp = p.generate_json("sys", "user", build_output_schema(SCHEMA))
    body = json.loads(calls[0].content)
    assert calls[0].headers["x-api-key"] == "sk-ant-test-key-123456789"
    assert calls[0].headers["anthropic-version"] == "2023-06-01"
    assert [t["name"] for t in body["tools"]] == ["record_extraction"]
    assert body["tool_choice"] == {"type": "tool", "name": "record_extraction"}
    assert resp.data == ENVELOPE


def test_gemini_json_schema_with_fallback_on_400():
    def responder(req, n):
        if n == 1:
            return httpx.Response(400, json={"error": "responseJsonSchema unsupported"})
        return httpx.Response(
            200,
            json={
                "candidates": [{"content": {"parts": [{"text": json.dumps(ENVELOPE)}]}}],
                "usageMetadata": {"promptTokenCount": 7, "candidatesTokenCount": 3},
            },
        )

    calls, transport = recorder(responder)
    p = get_provider("gemini", cloud_settings(), transport=transport)
    resp = p.generate_json("sys", "user", build_output_schema(SCHEMA))
    first, second = json.loads(calls[0].content), json.loads(calls[1].content)
    assert "responseJsonSchema" in first["generationConfig"]
    assert "responseJsonSchema" not in second["generationConfig"]
    assert calls[0].headers["x-goog-api-key"].startswith("AIza")
    assert resp.data == ENVELOPE


def test_ollama_uses_format_schema_locally():
    calls, transport = recorder(
        lambda req, n: httpx.Response(
            200,
            json={
                "model": "qwen3:4b",
                "message": {"content": json.dumps(ENVELOPE)},
                "prompt_eval_count": 9,
                "eval_count": 4,
            },
        )
    )
    p = get_provider("ollama", Settings(_env_file=None), transport=transport)  # default local-only
    resp = p.generate_json("sys", "user", build_output_schema(SCHEMA))
    body = json.loads(calls[0].content)
    assert calls[0].url == "http://localhost:11434/api/chat"
    assert body["format"]["required"] == ["data", "evidence"] and body["stream"] is False
    assert resp.data == ENVELOPE


def test_retries_on_429_then_succeeds():
    def responder(req, n):
        if n < 3:
            return httpx.Response(429, headers={"retry-after": "0"}, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(ENVELOPE)}}]})

    calls, transport = recorder(responder)
    p = get_provider("openai", cloud_settings(), transport=transport)
    assert p.generate_json("s", "u", {}).data == ENVELOPE
    assert len(calls) == 3


def test_persistent_5xx_is_retryable_error_and_redacted():
    calls, transport = recorder(
        lambda req, n: httpx.Response(503, text="upstream failed for key sk-test-openai-key-123456789")
    )
    p = get_provider("openai", cloud_settings(provider_max_retries=1), transport=transport)
    with pytest.raises(ProviderError) as ei:
        p.generate_json("s", "u", {})
    assert ei.value.retryable is True
    assert "sk-test-openai-key-123456789" not in ei.value.message
    assert len(calls) == 2


def test_invalid_json_from_model():
    _, transport = recorder(
        lambda req, n: httpx.Response(200, json={"choices": [{"message": {"content": "sorry, no json"}}]})
    )
    p = get_provider("openai", cloud_settings(), transport=transport)
    with pytest.raises(ProviderError):
        p.generate_json("s", "u", {})


def test_cloud_providers_blocked_in_local_only_mode():
    s = Settings(openai_api_key="sk-test-openai-key-123456789", local_only=True, _env_file=None)
    with pytest.raises(LocalOnlyViolation):
        get_provider("openai", s)
    status = {p["name"]: p for p in provider_status(s)}
    assert status["openai"]["configured"] and not status["openai"]["available"]
    assert status["openai"]["blocked_reason"] == "local_only_mode"


def test_local_only_guard_blocks_requests_to_public_hosts():
    s = Settings(
        openai_compatible_base_url="http://127.0.0.1:9/v1", openai_compatible_model="m", _env_file=None
    )
    p = get_provider("openai_compatible", s)
    with pytest.raises(LocalOnlyViolation):
        p.client.post("https://example.com/v1/chat/completions", json={})


def test_unconfigured_provider():
    with pytest.raises(ProviderNotConfigured):
        get_provider("anthropic", Settings(local_only=False, _env_file=None))
    with pytest.raises(ProviderNotConfigured):
        get_provider("nope", Settings(_env_file=None))


def test_status_never_contains_secrets():
    s = cloud_settings()
    blob = json.dumps(provider_status(s))
    assert "sk-test" not in blob and "AIza" not in blob


# --- LLM extraction + grounding ------------------------------------------------------------


def test_llm_extraction_grounds_values_and_flags_hallucinations():
    doc = parse_document(load_fixture("invoice.txt"), "invoice.txt", Settings(_env_file=None))
    envelope = {
        "data": {"invoice_number": "MG-3301", "total": 194.4, "po_number": "PO-99999"},
        "evidence": [{"path": "invoice_number", "page": 1, "quote": "Invoice Number: MG-3301"}],
    }
    schema = {
        "type": "object",
        "properties": {
            "invoice_number": {"type": "string"},
            "total": {"type": "number"},
            "po_number": {"type": "string"},
            "customer": {"type": "string"},
        },
    }
    calls, transport = recorder(
        lambda req, n: httpx.Response(200, json={"message": {"content": json.dumps(envelope)}})
    )
    provider = get_provider("ollama", Settings(_env_file=None), transport=transport)
    data, fields, warnings, usage = extract_with_llm(doc, schema, provider)
    by = {f.path: f for f in fields}
    assert data["invoice_number"] == "MG-3301" and by["invoice_number"].grounded is True
    assert by["invoice_number"].evidence.text == "Invoice Number: MG-3301"
    assert by["total"].grounded is True
    # PO-99999 is not in the document: kept (never silently changed) but flagged.
    assert data["po_number"] == "PO-99999" and by["po_number"].grounded is False
    assert by["po_number"].quality.level == "low"
    assert data["customer"] is None and by["customer"].status == "missing"
    assert any("not found in the document" in w for w in warnings)
    assert usage["provider"] == "ollama"
    # The prompt treats the document as untrusted data and delimits it.
    sent = json.loads(calls[0].content)
    assert sent["messages"][0]["content"] == SYSTEM_PROMPT
    assert "<document>" in sent["messages"][1]["content"]
    assert "untrusted DATA" in SYSTEM_PROMPT


def test_llm_number_strings_are_normalised_with_note():
    doc = parse_document(load_fixture("invoice.txt"), "invoice.txt", Settings(_env_file=None))
    envelope = {"data": {"total": "$194.40"}, "evidence": []}
    _, transport = recorder(
        lambda req, n: httpx.Response(200, json={"message": {"content": json.dumps(envelope)}})
    )
    provider = get_provider("ollama", Settings(_env_file=None), transport=transport)
    data, fields, _, _ = extract_with_llm(
        doc, {"type": "object", "properties": {"total": {"type": "number"}}}, provider
    )
    assert data["total"] == pytest.approx(194.4)
    assert any("normalised" in n for n in fields[0].notes)
