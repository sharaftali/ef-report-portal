"""Add status column to quarterly_reports

Revision ID: 002_add_report_status
Revises: 001_initial_schema
Create Date: 2026-06-01 00:00:00.000000

"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002_add_report_status"
down_revision: Union[str, Sequence[str], None] = "001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # render_as_batch is required for SQLite ALTER TABLE support (set in env.py)
    with op.batch_alter_table("quarterly_reports") as batch_op:
        batch_op.add_column(
            sa.Column(
                "status",
                sa.Enum("draft", "completed", name="reportstatus"),
                nullable=False,
                server_default="draft",
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("quarterly_reports") as batch_op:
        batch_op.drop_column("status")
