"""Secret redaction for logs and error messages."""

from __future__ import annotations

import logging
import re

_PATTERNS = [
    re.compile(r"sk-[A-Za-z0-9_\-]{16,}"),  # OpenAI-style keys
    re.compile(r"sk-ant-[A-Za-z0-9_\-]{16,}"),  # Anthropic keys
    re.compile(r"AIza[0-9A-Za-z_\-]{30,}"),  # Google API keys
    re.compile(r"pex_[A-Za-z0-9_\-]{16,}"),  # Persistora API keys
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s\"']+"),
    re.compile(
        r"(?i)((?:api[_-]?key|x-api-key|x-goog-api-key|password|secret|token)[\"']?\s*[:=]\s*[\"']?)[^\s\"',}]+"
    ),
]


def redact(text: str, extra_secrets: list[str] | None = None) -> str:
    if not text:
        return text
    for secret in extra_secrets or []:
        if secret and len(secret) >= 6:
            text = text.replace(secret, "[REDACTED]")
    for pat in _PATTERNS:
        if pat.groups:
            text = pat.sub(lambda m: m.group(1) + "[REDACTED]", text)
        else:
            text = pat.sub("[REDACTED]", text)
    return text


def redact_record(record: logging.LogRecord) -> logging.LogRecord:
    """Scrub secrets from a record's message and from its formatted traceback, in place."""
    if isinstance(record.args, tuple) and record.args:
        # Redact arguments one by one first, keeping msg/args intact: formatters such as uvicorn's
        # access log unpack the arguments. The whole message is collapsed only if a secret remains.
        record.args = tuple(redact(a) if isinstance(a, str) else a for a in record.args)
    try:
        message = record.getMessage()
    except Exception:  # pragma: no cover - a malformed record is left to the handler
        return record
    redacted = redact(message)
    if redacted != message:
        record.msg = redacted
        record.args = ()
    if record.exc_info and record.exc_info[0] is not None and not record.exc_text:
        try:
            text = logging.Formatter().formatException(record.exc_info)
        except Exception:  # pragma: no cover - defensive
            return record
        scrubbed = redact(text)
        if scrubbed != text:
            record.exc_text = scrubbed  # formatters reuse exc_text instead of formatting again
    return record


class RedactingFilter(logging.Filter):
    """Logging filter that scrubs secrets from every record."""

    def filter(self, record: logging.LogRecord) -> bool:
        redact_record(record)
        return True


_installed_factory: object | None = None


def install_log_redaction() -> None:
    """Redact every log record of the process, whichever logger or handler emits it.

    A filter on the root logger does not see records of child loggers (``persistora_extract.*``)
    and handlers configured later (uvicorn's) have no filter, so redaction happens where records
    are created: a wrapper around the log record factory. Handler filters stay as a second layer.
    """
    global _installed_factory
    current = logging.getLogRecordFactory()
    if current is not _installed_factory:
        previous = current

        def factory(*args, **kwargs) -> logging.LogRecord:
            return redact_record(previous(*args, **kwargs))

        logging.setLogRecordFactory(factory)
        _installed_factory = factory
    root = logging.getLogger()
    if not any(isinstance(f, RedactingFilter) for f in root.filters):
        root.addFilter(RedactingFilter())
    for name in ("", "uvicorn", "uvicorn.error", "uvicorn.access"):
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, RedactingFilter) for f in handler.filters):
                handler.addFilter(RedactingFilter())
