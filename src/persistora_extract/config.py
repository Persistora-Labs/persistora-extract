"""Runtime configuration.

All settings are read from environment variables prefixed with ``PERSISTORA_`` (or a ``.env``
file). Secrets use :class:`pydantic.SecretStr` so they never appear in ``repr()`` or logs.
Cloud providers are only usable when ``PERSISTORA_LOCAL_ONLY=false`` *and* their API key is set:
documents are never sent to a cloud provider without explicit configuration.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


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
    auth_enabled: bool = False
    api_keys: SecretStr | None = Field(
        default=None, description="Bootstrap keys as 'tenant:key,tenant2:key2' (hashed in memory)."
    )
    local_only: bool = Field(
        default=True, description="Refuse every provider endpoint that is not on a loopback/private network."
    )
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    rate_limit_per_minute: int = 240
    retention_hours: float = Field(
        default=0, description="Delete documents and results after N hours (0 = never)."
    )

    # --- limits --------------------------------------------------------------------------
    max_upload_mb: float = 25.0
    max_pages: int = 100
    max_image_pixels: int = 50_000_000
    max_zip_uncompressed_mb: float = 200.0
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

    # --- derived helpers -------------------------------------------------------------------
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


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
