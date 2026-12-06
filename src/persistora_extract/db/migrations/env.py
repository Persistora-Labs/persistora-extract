"""Alembic environment for Persistora Extract (configured programmatically)."""

from __future__ import annotations

from alembic import context
from sqlalchemy import engine_from_config, pool

from persistora_extract.db import Base

config = context.config
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=config.get_main_option("sqlalchemy.url"),
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section, {}), prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    with connectable.connect() as connection:
        if connection.dialect.name == "sqlite":
            # A batch migration rebuilds a table (create a copy, drop the original, rename). With
            # foreign keys enforced, dropping the original would cascade to its child rows, so
            # enforcement is off while migrating, as Alembic recommends. SQLite ignores this PRAGMA
            # inside a transaction; pysqlite opens none for it, and the commit ends the one
            # SQLAlchemy began, so Alembic starts (and commits) its own.
            connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
            connection.commit()
        context.configure(connection=connection, target_metadata=target_metadata, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
