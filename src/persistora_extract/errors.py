"""Error hierarchy shared by the pipeline, API, CLI and worker.

Every error carries a stable machine-readable ``code`` and an HTTP status so the API can
produce consistent error bodies without leaking internals.
"""

from __future__ import annotations

from typing import Any


class PersistoraError(Exception):
    code = "internal_error"
    status_code = 500
    retryable = False

    def __init__(self, message: str, *, code: str | None = None, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.message = message
        if code:
            self.code = code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        body: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body


class InvalidRequest(PersistoraError):
    code = "invalid_request"
    status_code = 422


class UnsupportedFileType(PersistoraError):
    code = "unsupported_file_type"
    status_code = 415


class FileTooLarge(PersistoraError):
    code = "file_too_large"
    status_code = 413


class LimitExceeded(PersistoraError):
    code = "limit_exceeded"
    status_code = 422


class CorruptDocument(PersistoraError):
    code = "corrupt_document"
    status_code = 422


class EncryptedDocument(PersistoraError):
    code = "encrypted_document"
    status_code = 422


class EmptyDocument(PersistoraError):
    code = "empty_document"
    status_code = 422


class InvalidSchema(PersistoraError):
    code = "invalid_schema"
    status_code = 422


class NotFound(PersistoraError):
    code = "not_found"
    status_code = 404


class Gone(PersistoraError):
    code = "gone"
    status_code = 410


class Conflict(PersistoraError):
    code = "conflict"
    status_code = 409


class Unauthorized(PersistoraError):
    code = "unauthorized"
    status_code = 401


class Forbidden(PersistoraError):
    """Signed in, but this person's role does not allow the action (403 permission_denied)."""

    code = "permission_denied"
    status_code = 403


class RateLimited(PersistoraError):
    code = "rate_limited"
    status_code = 429


class ProviderNotConfigured(PersistoraError):
    code = "provider_not_configured"
    status_code = 400


class LocalOnlyViolation(PersistoraError):
    code = "local_only_violation"
    status_code = 403


class ProviderError(PersistoraError):
    code = "provider_error"
    status_code = 502

    def __init__(self, message: str, *, retryable: bool = False, **kwargs: Any):
        super().__init__(message, **kwargs)
        self.retryable = retryable


class ProcessingTimeout(PersistoraError):
    code = "processing_timeout"
    status_code = 504


class OCRUnavailable(PersistoraError):
    code = "ocr_unavailable"
    status_code = 422


class Cancelled(PersistoraError):
    code = "cancelled"
    status_code = 409
