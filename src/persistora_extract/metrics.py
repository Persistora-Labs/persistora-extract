"""Prometheus metrics (exposed at GET /metrics)."""

from __future__ import annotations

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter("persistora_http_requests_total", "HTTP requests", ["method", "route", "status"])
HTTP_LATENCY = Histogram(
    "persistora_http_request_duration_seconds", "HTTP request latency", ["method", "route"]
)
DOCUMENTS_UPLOADED = Counter("persistora_documents_uploaded_total", "Documents uploaded", ["file_type"])
EXTRACTIONS_TOTAL = Counter("persistora_extractions_total", "Finished extraction jobs", ["status", "mode"])
EXTRACTION_DURATION = Histogram(
    "persistora_extraction_duration_seconds",
    "Successful extraction job duration",
    ["mode"],
    buckets=(0.5, 1, 2, 5, 10, 20, 30, 60, 120, 300),
)
