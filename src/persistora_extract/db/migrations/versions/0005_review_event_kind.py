"""review_events.kind: room for "duplicate_decision"

``kind`` was VARCHAR(16): enough for "correction" and "approval", not for the 18 characters of
"duplicate_decision". SQLite does not enforce the length; PostgreSQL rejects the insert. The
column becomes VARCHAR(32). No data changes on upgrade.

Downgrade shrinks it back, and first deletes the duplicate decisions, which no earlier version
reads and which would not fit.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-06 19:00:00
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("review_events", schema=None) as batch_op:
        batch_op.alter_column(
            "kind", existing_type=sa.String(length=16), type_=sa.String(length=32), existing_nullable=False
        )


def downgrade() -> None:
    op.execute("DELETE FROM review_events WHERE kind = 'duplicate_decision'")
    with op.batch_alter_table("review_events", schema=None) as batch_op:
        batch_op.alter_column(
            "kind", existing_type=sa.String(length=32), type_=sa.String(length=16), existing_nullable=False
        )
