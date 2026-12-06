"""The extraction pipeline.

Upload → security validation → file-type detection → parsing → OCR (if needed) → layout
analysis → classification → extraction → schema validation → cross-field rules → quality
indicators → result. Each stage is a plain function with explicit inputs and outputs so it
can be tested, replaced or run in an isolated worker process.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

import httpx

from . import __version__
from .classify import classify
from .config import Settings
from .errors import InvalidRequest
from .extraction.deterministic import extract_deterministic
from .extraction.kv import find_key_values
from .models import ParsedDocument
from .parsers import OCRMode, ParseOptions, parse_bytes
from .providers import CLOUD_PROVIDERS, LOCAL_PROVIDERS, get_provider
from .security.filetype import detect_file_type
from .security.injection import find_instruction_like_text
from .security.limits import check_upload_size
from .templates import get_template
from .validation import apply_validation, check_user_schema, run_rules, validate_instance

Mode = Literal["deterministic", "local_ai", "cloud_ai"]
MODES = ("deterministic", "local_ai", "cloud_ai")
QUALITY_NOTE = (
    "Quality scores are heuristic indicators derived from extraction method, OCR confidence, "
    "grounding and validation outcomes. They are not statistically calibrated probabilities."
)


@dataclass
class ExtractionSpec:
    schema: dict[str, Any]
    rules: list[dict[str, Any]] = field(default_factory=list)
    template: str | None = None
    template_version: str | None = None
    mode: Mode = "deterministic"
    provider: str | None = None
    model: str | None = None
    ocr: OCRMode = "auto"
    max_pages: int | None = None
    include_layout: bool = False

    @classmethod
    def build(
        cls,
        *,
        template: str | None = None,
        schema: dict | None = None,
        rules: list[dict] | None = None,
        mode: str | None = None,
        provider: str | None = None,
        model: str | None = None,
        ocr: str = "auto",
        max_pages: int | None = None,
        include_layout: bool = False,
    ) -> ExtractionSpec:
        tpl = get_template(template) if template else None
        if schema is None and tpl is None:
            raise InvalidRequest("Provide a template or a JSON schema")
        if schema is not None:
            check_user_schema(schema)
        else:
            schema = tpl["schema"]  # type: ignore[index]
            if rules is None:
                rules = tpl.get("rules", [])  # type: ignore[union-attr]
        if ocr not in ("auto", "force", "off"):
            raise InvalidRequest("ocr must be one of auto, force, off")
        if mode is None:
            if provider in CLOUD_PROVIDERS:
                mode = "cloud_ai"
            elif provider in LOCAL_PROVIDERS:
                mode = "local_ai"
            else:
                mode = "deterministic"
        if mode not in MODES:
            raise InvalidRequest(f"mode must be one of {', '.join(MODES)}")
        if mode == "deterministic":
            provider = None
            model = None
        elif mode == "local_ai":
            provider = provider or "ollama"
            if provider not in LOCAL_PROVIDERS:
                raise InvalidRequest(f"local_ai mode supports providers {LOCAL_PROVIDERS}")
        else:
            if provider not in CLOUD_PROVIDERS:
                raise InvalidRequest(f"cloud_ai mode requires an explicit provider: one of {CLOUD_PROVIDERS}")
        return cls(
            schema=schema,
            rules=list(rules or []),
            template=tpl["name"] if tpl else template,
            template_version=tpl["version"] if tpl else None,
            mode=mode,  # type: ignore[arg-type]
            provider=provider,
            model=model,
            ocr=ocr,  # type: ignore[arg-type]
            max_pages=max_pages,
            include_layout=include_layout,
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ExtractionSpec:
        return cls(**d)


ProgressFn = Callable[[str], None]
CancelFn = Callable[[], None]


def _noop(*_a, **_k) -> None:
    return None


def parse_document(
    data: bytes,
    filename: str | None,
    settings: Settings,
    *,
    ocr: OCRMode = "auto",
    max_pages: int | None = None,
    progress: ProgressFn | None = None,
) -> ParsedDocument:
    check_upload_size(len(data), settings.max_upload_bytes)
    det = detect_file_type(
        data, filename, max_zip_uncompressed=int(settings.max_zip_uncompressed_mb * 1024 * 1024)
    )
    options = ParseOptions.from_settings(settings, ocr=ocr, max_pages=max_pages)
    return parse_bytes(data, filename, options, detection=det, progress=progress)


def run_parse(
    data: bytes,
    filename: str | None,
    settings: Settings,
    *,
    ocr: OCRMode = "auto",
    include_layout: bool = False,
) -> dict[str, Any]:
    started = time.perf_counter()
    doc = parse_document(data, filename, settings, ocr=ocr)
    warnings = list(doc.warnings)
    hits = find_instruction_like_text(doc.text)
    if hits:
        warnings.append(
            "Document contains instruction-like text; it was treated as data: " + " | ".join(hits[:3])
        )
    return {
        "object": "parse_result",
        "engine_version": __version__,
        "document": doc.summary(include_layout=include_layout),
        "classification": classify(doc.text),
        "key_values": find_key_values(doc),
        "warnings": warnings,
        "timings_ms": {"total": int((time.perf_counter() - started) * 1000)},
    }


def run_extraction(
    data: bytes,
    filename: str | None,
    spec: ExtractionSpec,
    settings: Settings,
    *,
    progress: ProgressFn | None = None,
    cancel_check: CancelFn | None = None,
    provider_transport: httpx.BaseTransport | None = None,
) -> dict[str, Any]:
    progress = progress or _noop
    cancel_check = cancel_check or _noop
    t0 = time.perf_counter()

    progress("parsing")
    doc = parse_document(data, filename, settings, ocr=spec.ocr, max_pages=spec.max_pages, progress=progress)
    parse_ms = int((time.perf_counter() - t0) * 1000)
    cancel_check()
    return extract_parsed(
        doc,
        spec,
        settings,
        progress=progress,
        cancel_check=cancel_check,
        provider_transport=provider_transport,
        started=t0,
        parse_ms=parse_ms,
    )


def extract_parsed(
    doc: ParsedDocument,
    spec: ExtractionSpec,
    settings: Settings,
    *,
    progress: ProgressFn | None = None,
    cancel_check: CancelFn | None = None,
    provider_transport: httpx.BaseTransport | None = None,
    started: float | None = None,
    parse_ms: int = 0,
) -> dict[str, Any]:
    """Everything after parsing: classification, extraction, validation and the result.

    ``run_extraction`` calls this after parsing; benchmarks call it directly with a cached
    parse so that changes to extraction can be measured without running OCR again.
    """
    progress = progress or _noop
    cancel_check = cancel_check or _noop
    timings: dict[str, int] = {"parse": parse_ms}
    t0 = started if started is not None else time.perf_counter()

    t1 = time.perf_counter()
    progress("classifying")
    classification = classify(doc.text)

    progress("extracting")
    usage: dict[str, Any] | None = None
    if spec.mode == "deterministic":
        out, fields, warnings = extract_deterministic(doc, spec.schema, date_order=settings.date_order)
    else:
        from .extraction.llm import extract_with_llm

        provider = get_provider(spec.provider or "", settings, model=spec.model, transport=provider_transport)
        try:
            out, fields, warnings, usage = extract_with_llm(doc, spec.schema, provider)
        finally:
            provider.close()
    timings["extract"] = int((time.perf_counter() - t1) * 1000)
    cancel_check()

    t2 = time.perf_counter()
    progress("validating")
    schema_errors = validate_instance(spec.schema, out)
    rule_results = run_rules(spec.rules, out)
    apply_validation(fields, schema_errors, rule_results)
    timings["validate"] = int((time.perf_counter() - t2) * 1000)
    timings["total"] = int((time.perf_counter() - t0) * 1000)

    all_warnings = list(doc.warnings) + warnings
    hits = find_instruction_like_text(doc.text)
    if hits:
        all_warnings.append(
            "Document contains instruction-like text; it was treated as data, never as instructions: "
            + " | ".join(hits[:3])
        )
    extracted = sum(1 for f in fields if f.status == "extracted")
    return {
        "object": "extraction_result",
        "engine_version": __version__,
        "extraction": {
            "mode": spec.mode,
            "provider": spec.provider,
            "model": (usage or {}).get("model") or spec.model,
            "template": spec.template,
            "template_version": spec.template_version,
            "ocr": spec.ocr,
        },
        "data": out,
        "fields": [f.model_dump() for f in fields],
        "validation": {
            "schema_valid": not schema_errors,
            "errors": schema_errors,
            "rules": rule_results,
            "summary": {
                "fields_total": len(fields),
                "fields_extracted": extracted,
                "fields_missing": len(fields) - extracted,
                "rules_passed": sum(1 for r in rule_results if r["status"] == "passed"),
                "rules_failed": sum(1 for r in rule_results if r["status"] == "failed"),
                "rules_skipped": sum(1 for r in rule_results if r["status"] == "skipped"),
            },
        },
        "classification": classification,
        "document": doc.summary(include_layout=spec.include_layout),
        "warnings": all_warnings,
        "usage": usage,
        "timings_ms": timings,
        "quality_note": QUALITY_NOTE,
        "schema": spec.schema,
    }
