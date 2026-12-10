"""staff roles, client-level access, and the client of each export record

Additive only:

- ``staff_accounts.role`` (owner, approver or preparer), ``all_clients`` and ``invited_by``.
  Accounts that exist before this migration become **approvers with every client**: exactly
  what they could do before (upload, review, approve, export, manage clients). Nobody becomes an
  owner by upgrading; an operator promotes the firm's owner with
  ``persistora-extract staff set-role <e-mail> owner``.
- ``staff_client_access``: the clients an account limited to some clients may work on.
- ``export_records.client_id``, filled from the record's batch where the batch still exists, so
  client-limited staff see the export history of their clients. Records whose batch was deleted
  keep no client and are seen by staff with every client (and API keys), as before.

Downgrade drops the new table and columns; roles and client limits are lost (every account can
do everything again), nothing else is touched.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09 18:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("staff_accounts", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("role", sa.String(length=16), nullable=False, server_default="approver")
        )
        batch_op.add_column(
            sa.Column("all_clients", sa.Boolean(), nullable=False, server_default=sa.true())
        )
        batch_op.add_column(sa.Column("invited_by", sa.String(length=40), nullable=True))

    op.create_table(
        "staff_client_access",
        sa.Column("staff_id", sa.String(length=40), nullable=False),
        sa.Column("client_id", sa.String(length=40), nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["staff_id"], ["staff_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["client_id"], ["clients.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("staff_id", "client_id"),
    )
    with op.batch_alter_table("staff_client_access", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_staff_client_access_client_id"), ["client_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_staff_client_access_tenant_id"), ["tenant_id"], unique=False)

    with op.batch_alter_table("export_records", schema=None) as batch_op:
        batch_op.add_column(sa.Column("client_id", sa.String(length=40), nullable=True))
        batch_op.create_index(batch_op.f("ix_export_records_client_id"), ["client_id"], unique=False)

    # The client of every export whose batch still exists (same tenant).
    op.execute(
        """
        UPDATE export_records SET client_id = (
            SELECT batches.client_id FROM batches
            WHERE batches.id = export_records.batch_id AND batches.tenant_id = export_records.tenant_id
        )
        WHERE batch_id IS NOT NULL
        """
    )


def downgrade() -> None:
    with op.batch_alter_table("export_records", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_export_records_client_id"))
        batch_op.drop_column("client_id")
    with op.batch_alter_table("staff_client_access", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_staff_client_access_tenant_id"))
        batch_op.drop_index(batch_op.f("ix_staff_client_access_client_id"))
    op.drop_table("staff_client_access")
    with op.batch_alter_table("staff_accounts", schema=None) as batch_op:
        batch_op.drop_column("invited_by")
        batch_op.drop_column("all_clients")
        batch_op.drop_column("role")
