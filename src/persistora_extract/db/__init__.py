"""Database models and session management (SQLite by default, PostgreSQL supported)."""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    true,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def utcnow() -> datetime:
    return datetime.now(UTC)


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(12)}"


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON}


class UTCDateTime(DateTime):
    """Timezone-aware UTC datetimes on every backend (SQLite drops tzinfo)."""

    cache_ok = True

    def __init__(self) -> None:
        super().__init__(timezone=True)


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record) -> None:  # pragma: no cover - backend specific
    if dbapi_conn.__class__.__module__.startswith("sqlite3"):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA busy_timeout=30000")
        cur.close()


class ApiKey(Base):
    __tablename__ = "api_keys"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("key"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200), default="")
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class StaffAccount(Base):
    """A named person at a firm who signs in with an e-mail address and a password.

    Accounts are invite-only: an operator creates one (``persistora-extract staff invite``) and
    the person sets a password through a one-time invitation link (or the firm's owner invites
    them from the Team page). The account belongs to one tenant (the firm). ``invite_hash`` holds
    the SHA-256 of the pending invitation token (never the token); reissuing an invitation
    replaces it.

    ``role`` is "owner" (everything, including the team), "approver" (review, approve, export) or
    "preparer" (upload, review and correct; no approval or export); see access.py. With
    ``all_clients`` false the account reaches only the clients listed in ``staff_client_access``
    (and nothing that belongs to no client). Accounts made before migration 0007 are approvers
    with every client, which is what they could do before.
    """

    __tablename__ = "staff_accounts"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("stf"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    invite_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, unique=True)
    invite_expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    activated_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_sign_in_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    role: Mapped[str] = mapped_column(String(16), default="approver", server_default="approver")
    all_clients: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())
    invited_by: Mapped[str | None] = mapped_column(String(40), nullable=True)


class StaffClientAccess(Base):
    """A client a staff account without ``all_clients`` may work on."""

    __tablename__ = "staff_client_access"
    staff_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("staff_accounts.id", ondelete="CASCADE"), primary_key=True
    )
    client_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("clients.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class StaffSession(Base):
    """A signed-in browser of a staff account. Only the token's SHA-256 is stored."""

    __tablename__ = "staff_sessions"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ses"))
    staff_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("staff_accounts.id", ondelete="CASCADE"), index=True
    )
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime())
    last_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("doc"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    media_type: Mapped[str] = mapped_column(String(128))
    file_type: Mapped[str] = mapped_column(String(16))
    size_bytes: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255))
    page_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preview_pages: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class SavedSchema(Base):
    __tablename__ = "schemas"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("sch"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    json_schema: Mapped[dict[str, Any]] = mapped_column(JSON)
    rules: Mapped[list[Any]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)


class Extraction(Base):
    __tablename__ = "extractions"
    __table_args__ = (Index("ix_extractions_queue", "status", "next_attempt_at", "created_at"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("ext"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    document_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("documents.id", ondelete="CASCADE"), index=True
    )
    schema_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    template: Mapped[str | None] = mapped_column(String(64), nullable=True)
    template_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    spec: Mapped[dict[str, Any]] = mapped_column(JSON)
    mode: Mapped[str] = mapped_column(String(32))
    provider: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    stage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, default=3)
    error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancel_requested: Mapped[bool] = mapped_column(Boolean, default=False)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    corrected_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    corrected_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    # Values a reviewer typed in that the document does not carry (account code, tax code,
    # description). Kept apart from the extractor's result and from corrected_data, so the
    # generic JSON and CSV exports are unchanged; every change is a review event.
    entered_data: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    worker_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    started_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    next_attempt_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)


class ReviewEvent(Base):
    """Append-only review history of one extraction: field corrections and approvals.

    ``kind`` is "correction" (``field``, ``previous_value``, ``new_value``), "approval"
    (``new_value`` holds the approved values and any issues the reviewer acknowledged) or
    "duplicate_decision" (``field`` is the other extraction; ``new_value`` the decision and reason).
    ``reviewer`` is the name recorded with the event. ``actor_type`` says who made the change:
    "staff" (a signed-in staff account, ``actor_id`` its id, and ``reviewer`` its name, not a name
    typed in), "api_key" (``actor_id`` the key's id, or None for a key from PERSISTORA_API_KEYS;
    ``reviewer`` is then whatever the caller sent) or None (events from before migration 0006, and
    servers without authentication: ``reviewer`` is a name typed in, not an identity).
    """

    __tablename__ = "review_events"
    __table_args__ = (Index("ix_review_events_extraction", "extraction_id", "id"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    extraction_id: Mapped[str] = mapped_column(String(40), ForeignKey("extractions.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))  # VARCHAR(32) since migration 0005
    field: Mapped[str | None] = mapped_column(String(255), nullable=True)
    previous_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    new_value: Mapped[Any | None] = mapped_column(JSON, nullable=True)
    reviewer: Mapped[str | None] = mapped_column(String(100), nullable=True)
    source: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    actor_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(40), nullable=True)


class Client(Base):
    """A bookkeeping firm's client: a workspace that groups that client's batches.

    A client lives inside one tenant (the firm's API key). It organises work; it is not a
    security boundary: anyone with the tenant's key sees every client of the tenant.
    ``name_key`` is the name folded for uniqueness inside the tenant.
    """

    __tablename__ = "clients"
    __table_args__ = (UniqueConstraint("tenant_id", "name_key", name="uq_clients_tenant_name"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("cli"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    name: Mapped[str] = mapped_column(String(200))
    name_key: Mapped[str] = mapped_column(String(200))
    accounting_system: Mapped[str | None] = mapped_column(String(100), nullable=True)
    default_currency: Mapped[str | None] = mapped_column(String(3), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class Batch(Base):
    """A set of invoices a bookkeeper uploads, reviews and exports together, inside one tenant.

    ``last_item_id`` is the item the reviewer last opened, so the batch can be resumed at the
    same place after a refresh, a restart or from another browser. ``client_id`` is optional:
    batches made before clients existed have none and keep working.
    """

    __tablename__ = "batches"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bat"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    client_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("clients.id", name="fk_batches_client_id"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    template: Mapped[str] = mapped_column(String(64), default="invoice")
    last_item_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class BatchItem(Base):
    """One uploaded file of a batch and its current extraction.

    A file rejected at upload (unsupported type, too large) has no document and keeps the
    reason. Retrying a failed file creates a new extraction and points ``extraction_id`` at it;
    earlier attempts stay in ``extractions``. A file is in a batch at most once (same content).
    """

    __tablename__ = "batch_items"
    __table_args__ = (
        UniqueConstraint("batch_id", "sha256", name="uq_batch_items_content"),
        Index("ix_batch_items_batch", "batch_id", "position"),
    )
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("bit"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    batch_id: Mapped[str] = mapped_column(String(40), ForeignKey("batches.id", ondelete="CASCADE"))
    position: Mapped[int] = mapped_column(Integer)
    filename: Mapped[str] = mapped_column(String(255))
    sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)  # unknown when too large
    document_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("documents.id", ondelete="SET NULL"), nullable=True
    )
    extraction_id: Mapped[str | None] = mapped_column(
        String(40), ForeignKey("extractions.id", ondelete="SET NULL"), nullable=True
    )
    retries: Mapped[int] = mapped_column(Integer, default=0)
    upload_error_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    upload_error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ExportRecord(Base):
    """One batch export: who exported which approved invoices, when, and the file they got.

    ``items`` lists every invoice in the file (item id, extraction id, file name and the id of
    the approval whose values were written). ``repeated`` lists the extraction ids that an earlier
    export of the batch already held. The file itself is kept for an exact re-download under
    ``storage_key`` until retention removes it (``file_purged_at``); the record stays, so the
    history is readable after the file, the documents or the batch are gone (``batch_name`` and
    ``client_name`` are copies). ``actor_*`` as on ReviewEvent.
    """

    __tablename__ = "export_records"
    __table_args__ = (Index("ix_export_records_batch", "tenant_id", "batch_id", "created_at"),)
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_id("exp"))
    tenant_id: Mapped[str] = mapped_column(String(64), index=True)
    batch_id: Mapped[str | None] = mapped_column(
        String(40),
        ForeignKey("batches.id", name="fk_export_records_batch_id", ondelete="SET NULL"),
        nullable=True,
    )
    batch_name: Mapped[str] = mapped_column(String(200))
    # The batch's client when exported (since migration 0007): who may see the record. Records
    # of batches without a client have none and are seen by staff with every client.
    client_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    client_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    profile: Mapped[str] = mapped_column(String(64))
    filename: Mapped[str] = mapped_column(String(255))
    rows: Mapped[int] = mapped_column(Integer)
    excluded: Mapped[int] = mapped_column(Integer, default=0)
    sha256: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    storage_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    items: Mapped[list[Any]] = mapped_column(JSON, default=list)
    repeated: Mapped[list[Any]] = mapped_column(JSON, default=list)
    actor_type: Mapped[str | None] = mapped_column(String(16), nullable=True)
    actor_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    actor_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="api")
    downloads: Mapped[int] = mapped_column(Integer, default=1)
    last_downloaded_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)
    last_downloaded_by: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, index=True)
    file_purged_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("tenant_id", "endpoint", "key", name="uq_idempotency"),)
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(String(64))
    endpoint: Mapped[str] = mapped_column(String(64))
    key: Mapped[str] = mapped_column(String(255))
    request_hash: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


def as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def make_engine(url: str) -> Engine:
    kwargs: dict[str, Any] = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    return create_engine(url, **kwargs)


def make_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)


def migrate(url: str) -> None:
    """Apply Alembic migrations up to head."""
    from alembic import command
    from alembic.config import Config

    if url.startswith("sqlite:///"):
        Path(url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.upgrade(cfg, "head")


def downgrade(url: str, revision: str = "base") -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))
    command.downgrade(cfg, revision)
