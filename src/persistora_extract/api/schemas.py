"""Request/response models for the REST API (drive the OpenAPI document)."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str | None = None
    details: dict[str, Any] | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class DocumentOut(BaseModel):
    object: Literal["document"] = "document"
    id: str
    filename: str
    media_type: str
    file_type: str
    size_bytes: int
    sha256: str
    page_count: int | None = None
    preview_pages: int = 0
    created_at: datetime
    expires_at: datetime | None = None


class ExtractionCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    document_id: str = Field(description="ID returned by POST /v1/documents")
    template: str | None = Field(default=None, description="Built-in template name, e.g. 'invoice'")
    schema_id: str | None = Field(default=None, description="ID of a schema saved with POST /v1/schemas")
    json_schema: dict[str, Any] | None = Field(default=None, alias="schema", description="Inline JSON Schema")
    rules: list[dict[str, Any]] | None = Field(default=None, description="Cross-field validation rules")
    mode: Literal["deterministic", "local_ai", "cloud_ai"] | None = Field(
        default=None, description="Defaults to deterministic, or is inferred from provider"
    )
    provider: Literal["ollama", "openai_compatible", "openai", "anthropic", "gemini"] | None = None
    model: str | None = Field(default=None, max_length=128)
    ocr: Literal["auto", "force", "off"] = "auto"
    max_pages: int | None = Field(default=None, ge=1, le=10_000)
    include_layout: bool = False


class ExtractionOut(BaseModel):
    object: Literal["extraction"] = "extraction"
    id: str
    document_id: str
    status: Literal["queued", "running", "succeeded", "failed", "cancelled"]
    stage: str | None = None
    mode: str
    provider: str | None = None
    model: str | None = None
    template: str | None = None
    template_version: str | None = None
    schema_id: str | None = None
    attempts: int
    max_attempts: int
    cancel_requested: bool
    error: ErrorBody | None = None
    corrected: bool = False
    summary: dict[str, Any] | None = None
    document: dict[str, str] | None = Field(
        default=None, description="The document's filename and file_type (GET and list responses)"
    )
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None


def _finite_json(value: Any, path: str = "data") -> Any:
    """Reject NaN and ±Infinity anywhere in a JSON value.

    Python's JSON parser accepts them (``1e400``, ``NaN``), but they cannot be written back as
    JSON: once stored, every later response that includes them fails.
    """
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{path} must be a finite number")
    if isinstance(value, dict):
        for k, v in value.items():
            _finite_json(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            _finite_json(v, f"{path}[{i}]")
    return value


def _optional_name(v: str | None) -> str | None:
    """A name that may be left out (a signed-in staff account's own name is used instead)."""
    if v is None:
        return None
    return v.strip() or None


def _required_text(v: str) -> str:
    """A name or reason that must say something: surrounding spaces are dropped, blank is refused."""
    if not v.strip():
        raise ValueError("must not be empty")
    return v.strip()


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any]

    _finite = field_validator("data")(_finite_json)


class ReviewCorrectionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any] = Field(
        min_length=1,
        description='Reviewed fields to set, e.g. {"tax": 52.0}. Null or "" clears a value.',
    )
    reviewer: str | None = Field(default=None, max_length=100, description="Name recorded with the change")


class ReviewApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: str | None = Field(
        default=None,
        max_length=100,
        description="Name recorded with the approval. Required with an API key; ignored for a signed-in "
        "staff account, whose own name is recorded.",
    )
    acknowledge_issues: bool = Field(
        default=False,
        description="Approve although warnings (failed rules, empty optional fields) remain",
    )
    expected_version: int | None = Field(
        default=None,
        ge=0,
        description="The review version the reviewer saw (GET .../review 'version'). If the review "
        "changed since, nothing is approved: 409 review_changed with details.current_version.",
    )

    _reviewer = field_validator("reviewer")(_optional_name)


class SchemaCreate(BaseModel):
    model_config = ConfigDict(populate_by_name=True, extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    json_schema: dict[str, Any] = Field(alias="schema")
    rules: list[dict[str, Any]] = Field(default_factory=list)


class SchemaOut(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    object: Literal["schema"] = "schema"
    id: str
    name: str
    description: str
    json_schema: dict[str, Any] = Field(serialization_alias="schema")
    rules: list[dict[str, Any]]
    created_at: datetime


class Page(BaseModel):
    object: Literal["list"] = "list"
    data: list[Any]
    has_more: bool
    next_cursor: str | None = None


class BatchCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(
        min_length=1, max_length=200, description="e.g. 'Juniper Street Bakery, November bills'"
    )
    template: str = Field(default="invoice", description="Template every file is extracted with")
    client_id: str | None = Field(
        default=None, max_length=40, description="The client this batch belongs to (optional)"
    )

    _name = field_validator("name")(_required_text)


class BatchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    client_id: str | None = Field(
        default=None, max_length=40, description="Move the batch to this client; null removes the client"
    )


class BatchPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=40, description="The batch item opened last")


def _currency(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    code = v.strip().upper()
    if len(code) != 3 or not code.isascii() or not code.isalpha():
        raise ValueError("must be a three-letter ISO 4217 code such as USD")
    return code


def _optional_text(v: str | None) -> str | None:
    return v.strip() or None if isinstance(v, str) else v


class ClientCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200, description="e.g. 'Juniper Street Bakery'")
    accounting_system: str | None = Field(
        default=None,
        max_length=100,
        description="The client's accounting system, as the firm names it (a label; no compatibility implied)",
    )
    default_currency: str | None = Field(
        default=None,
        description="ISO 4217 code. Offered to the reviewer when an invoice has no currency; never applied silently.",
    )

    _check_currency = field_validator("default_currency")(_currency)
    _strip = field_validator("accounting_system")(_optional_text)

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must not be empty")
        return v.strip()


class ClientUpdate(BaseModel):
    """Only the fields sent change; null clears an optional field."""

    model_config = ConfigDict(extra="forbid")
    name: str | None = Field(default=None, min_length=1, max_length=200)
    accounting_system: str | None = Field(default=None, max_length=100)
    default_currency: str | None = None

    _check_currency = field_validator("default_currency")(_currency)
    _strip = field_validator("accounting_system")(_optional_text)


class DuplicateDecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    other_extraction_id: str = Field(min_length=1, max_length=40, description="The matching invoice")
    decision: Literal["not_duplicate", "duplicate"] = Field(
        description="not_duplicate: both invoices are genuine. duplicate: this invoice repeats the other "
        "one and is left out of accounting exports (nothing is deleted)."
    )
    reason: str = Field(min_length=1, max_length=500, description="Why, in the reviewer's words")
    reviewer: str | None = Field(
        default=None,
        max_length=100,
        description="Required with an API key; a signed-in staff account's own name is recorded instead.",
    )

    _required = field_validator("reason")(_required_text)
    _reviewer = field_validator("reviewer")(_optional_name)
