"""Runtime configuration.

All settings are read from environment variables prefixed with ``PERSISTORA_`` (or a ``.env``
file). Secrets use :class:`pydantic.SecretStr` so they never appear in ``repr()`` or logs.
Cloud providers are only usable when ``PERSISTORA_LOCAL_ONLY=false`` *and* their API key is set:
documents are never sent to a cloud provider without explicit configuration. Setting
``PERSISTORA_API_KEYS`` turns authentication on unless ``PERSISTORA_AUTH_ENABLED`` is set explicitly.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_RECOMMENDED_KEY_LENGTH = 16

_EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$")


def pilot_contact_href(value: str) -> str | None:
    """A pilot contact as a safe link: ``mailto:<address>`` for an e-mail address, the URL itself
    for an ``https://`` URL with a host, otherwise None (never ``javascript:`` or another scheme)."""
    value = value.strip()
    if not value or len(value) > 500 or any(c.isspace() or ord(c) < 32 for c in value):
        return None
    if value.lower().startswith("mailto:"):
        value = value[len("mailto:") :]
    if _EMAIL.match(value):
        return f"mailto:{value}"
    parts = urlsplit(value)
    if parts.scheme.lower() == "https" and parts.hostname and not parts.username and not parts.password:
        return value
    return None


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="PERSISTORA_", env_file=".env", extra="ignore")

    # --- storage -------------------------------------------------------------------------
    data_dir: Path = Path("./data")
    database_url: str | None = Field(
        default=None, description="SQLAlchemy URL. Defaults to SQLite inside data_dir."
    )
    web_dir: Path | None = Field(default=None, description="Directory with the built web UI to serve at /")
    export_profiles_file: Path | None = Field(
        default=None,
        description="JSON file with accounting CSV export profiles (column mappings) next to the built-in one.",
    )

    # --- security ------------------------------------------------------------------------
    auth_enabled: bool = Field(
        default=False,
        description="Require an API key. Turned on automatically when api_keys is set, unless set explicitly.",
    )
    api_keys: SecretStr | None = Field(
        default=None, description="Bootstrap keys as 'tenant:key,tenant2:key2' (hashed in memory)."
    )
    local_only: bool = Field(
        default=True, description="Refuse every provider endpoint that is not on a loopback/private network."
    )
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    allowed_hosts: str = Field(
        default="localhost,127.0.0.1,[::1]",
        description="Host header values the API answers to (comma list, ports ignored, '*' disables the check).",
    )
    rate_limit_per_minute: int = 240
    auth_failures_per_minute: int = Field(
        default=10,
        description="Requests with a wrong API key allowed per client IP and minute (0 = no limit).",
    )
    retention_hours: float = Field(
        default=0,
        description="Delete documents and results, and the files of past exports, after N hours (0 = never).",
    )
    staff_session_hours: int = Field(
        default=12,
        ge=1,
        le=720,
        description="How long a staff sign-in lasts before the person signs in again (hours).",
    )
    public_url: str = Field(
        default="",
        description=(
            "The address people open the workspace at, e.g. https://extract.example.com. Used to "
            "print staff invitation links; empty prints the path only."
        ),
    )

    # --- public pages ----------------------------------------------------------------------
    pilot_contact: str = Field(
        default="",
        description=(
            "Where the public home page sends 'Request a pilot': an e-mail address or an https:// URL "
            "(a form or booking page). Empty hides the button. Shown to anyone who can open the site."
        ),
    )
    support_contact: str = Field(
        default="",
        description=(
            "Where customers report a wrong extraction, ask for a data export or account closure: an "
            "e-mail address or an https:// URL. Empty uses PERSISTORA_PILOT_CONTACT. Shown to anyone "
            "who can open the site."
        ),
    )

    # --- limits --------------------------------------------------------------------------
    max_upload_mb: float = 25.0
    max_pages: int = 100
    max_image_pixels: int = 50_000_000
    max_zip_uncompressed_mb: float = 50.0
    max_text_chars: int = 5_000_000
    job_timeout_seconds: int = 300

    # --- worker --------------------------------------------------------------------------
    worker_enabled: bool = True
    worker_threads: int = 2
    isolation: Literal["process", "thread"] = Field(
        default="process", description="Run each job in a child process (killable on timeout) or a thread."
    )
    job_memory_limit_mb: int = Field(
        default=4096,
        description="Address-space limit for each job's child process on Linux/macOS (0 disables; ignored on Windows).",
    )
    max_attempts: int = 3
    poll_interval_seconds: float = 0.5

    # --- OCR -----------------------------------------------------------------------------
    ocr_engine: Literal["rapidocr", "tesseract", "none"] = "rapidocr"
    ocr_dpi: int = 200
    tesseract_cmd: str = "tesseract"
    tesseract_lang: str = "eng"
    date_order: Literal["MDY", "DMY", "YMD"] = Field(
        default="MDY", description="Tie-breaker for ambiguous numeric dates such as 03/04/2024."
    )

    # --- AI providers ----------------------------------------------------------------------
    provider_timeout_seconds: float = 120.0
    provider_max_retries: int = 2

    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"

    openai_compatible_base_url: str | None = None
    openai_compatible_api_key: SecretStr | None = None
    openai_compatible_model: str | None = None

    openai_api_key: SecretStr | None = None
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-6-luna"

    anthropic_api_key: SecretStr | None = None
    anthropic_base_url: str = "https://api.anthropic.com"
    anthropic_model: str = "claude-haiku-5-5"

    gemini_api_key: SecretStr | None = None
    gemini_base_url: str = "https://generativelanguage.googleapis.com"
    gemini_model: str = "gemini-3.5-flash-lite"

    # --- validation ------------------------------------------------------------------------
    @model_validator(mode="after")
    def _auth_follows_keys(self) -> Settings:
        """Bootstrap keys turn authentication on unless PERSISTORA_AUTH_ENABLED was set explicitly."""
        keys = self.api_keys.get_secret_value().strip() if self.api_keys is not None else ""
        if keys and "auth_enabled" not in self.model_fields_set:
            self.auth_enabled = True
        return self

    # --- derived helpers -------------------------------------------------------------------
    @property
    def auth_disabled_despite_keys(self) -> bool:
        """Keys are configured but PERSISTORA_AUTH_ENABLED=false was set explicitly."""
        return (
            not self.auth_enabled
            and self.api_keys is not None
            and bool(self.api_keys.get_secret_value().strip())
        )

    @property
    def pilot_contact_href(self) -> str | None:
        """``PERSISTORA_PILOT_CONTACT`` as a link (``mailto:`` or ``https://``), or None when unset or unusable."""
        return pilot_contact_href(self.pilot_contact)

    @property
    def support_contact_href(self) -> str | None:
        """``PERSISTORA_SUPPORT_CONTACT`` (else the pilot contact) as a safe link, or None."""
        return (
            pilot_contact_href(self.support_contact)
            if self.support_contact.strip()
            else self.pilot_contact_href
        )

    @property
    def allowed_host_list(self) -> list[str]:
        """Allowed Host names, lower-case and without ports; ``["*"]`` means any host."""
        from .security.http_guard import parse_host_list

        return parse_host_list(self.allowed_hosts)

    @property
    def resolved_database_url(self) -> str:
        if self.database_url:
            return self.database_url
        return f"sqlite:///{(self.data_dir / 'persistora.db').resolve().as_posix()}"

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def bootstrap_keys(self) -> list[tuple[str, str]]:
        """Return (tenant, key) pairs from PERSISTORA_API_KEYS."""
        if not self.api_keys:
            return []
        pairs: list[tuple[str, str]] = []
        for item in self.api_keys.get_secret_value().split(","):
            item = item.strip()
            if not item:
                continue
            if ":" not in item:
                raise ValueError("PERSISTORA_API_KEYS entries must look like 'tenant:key'")
            tenant, key = item.split(":", 1)
            pairs.append((tenant.strip(), key.strip()))
        return pairs

    def security_warnings(self) -> list[str]:
        """Configuration choices worth a warning at startup (never refuses to start)."""
        warnings: list[str] = []
        if self.auth_disabled_despite_keys:
            warnings.append(
                "PERSISTORA_API_KEYS is set but PERSISTORA_AUTH_ENABLED=false: authentication is OFF and "
                "the keys are ignored. Anyone who can reach the server can read and change every document."
            )
        if self.pilot_contact.strip() and self.pilot_contact_href is None:
            warnings.append(
                "PERSISTORA_PILOT_CONTACT is neither an e-mail address nor an https:// URL, so the "
                "'Request a pilot' button is hidden."
            )
        if self.support_contact.strip() and pilot_contact_href(self.support_contact) is None:
            warnings.append(
                "PERSISTORA_SUPPORT_CONTACT is neither an e-mail address nor an https:// URL, so the "
                "support contact is not shown."
            )
        short = sorted({t for t, k in self.bootstrap_keys() if len(k) < MIN_RECOMMENDED_KEY_LENGTH})
        if short:
            warnings.append(
                f"PERSISTORA_API_KEYS: the key for tenant(s) {', '.join(repr(t) for t in short)} is shorter "
                f"than {MIN_RECOMMENDED_KEY_LENGTH} characters and easy to guess. Use long random keys "
                "(for example from `persistora-extract keys create`)."
            )
        return warnings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
