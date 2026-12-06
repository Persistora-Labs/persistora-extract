"""clients: a workspace per bookkeeping client; reviewer-entered accounting values

Additive only: a new ``clients`` table, an optional ``batches.client_id`` and an optional
``extractions.entered_data``. Existing batches keep ``client_id`` empty and stay usable.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-06 18:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "clients",
        sa.Column("id", sa.String(length=40), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("name_key", sa.String(length=200), nullable=False),
        sa.Column("accounting_system", sa.String(length=100), nullable=True),
        sa.Column("default_currency", sa.String(length=3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name_key", name="uq_clients_tenant_name"),
    )
    with op.batch_alter_table("clients", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_clients_tenant_id"), ["tenant_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_clients_created_at"), ["created_at"], unique=False)

    with op.batch_alter_table("batches", schema=None) as batch_op:
        batch_op.add_column(sa.Column("client_id", sa.String(length=40), nullable=True))
        batch_op.create_foreign_key("fk_batches_client_id", "clients", ["client_id"], ["id"])
        batch_op.create_index(batch_op.f("ix_batches_client_id"), ["client_id"], unique=False)

    with op.batch_alter_table("extractions", schema=None) as batch_op:
        batch_op.add_column(sa.Column("entered_data", sa.JSON(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("extractions", schema=None) as batch_op:
        batch_op.drop_column("entered_data")
    with op.batch_alter_table("batches", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_batches_client_id"))
        batch_op.drop_constraint("fk_batches_client_id", type_="foreignkey")
        batch_op.drop_column("client_id")
    with op.batch_alter_table("clients", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_clients_created_at"))
        batch_op.drop_index(batch_op.f("ix_clients_tenant_id"))
    op.drop_table("clients")
