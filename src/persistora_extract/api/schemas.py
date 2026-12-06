"""Request/response models for the REST API (drive the OpenAPI document)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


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
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    duration_ms: int | None = None


class CorrectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any]


class ReviewCorrectionsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    changes: dict[str, Any] = Field(
        min_length=1,
        description='Reviewed fields to set, e.g. {"tax": 52.0}. Null or "" clears a value.',
    )
    reviewer: str | None = Field(default=None, max_length=100, description="Name recorded with the change")


class ReviewApproveIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reviewer: str = Field(min_length=1, max_length=100, description="Name recorded with the approval")
    acknowledge_issues: bool = Field(
        default=False,
        description="Approve although warnings (failed rules, empty optional fields) remain",
    )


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


class BatchPositionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: str = Field(min_length=1, max_length=40, description="The batch item opened last")
