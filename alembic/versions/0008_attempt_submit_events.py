"""attempt submit events telemetry

Revision ID: 0008
Revises: 0007
Create Date: 2026-07-12
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "attempt_submit_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("attempt_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(length=16), nullable=False),
        sa.Column("stage", sa.String(length=16), nullable=False),
        sa.Column("outcome", sa.String(length=32), nullable=False),
        sa.Column("answered", sa.Integer(), nullable=True),
        sa.Column("unanswered", sa.Integer(), nullable=True),
        sa.Column("total", sa.Integer(), nullable=True),
        sa.Column("detail", sa.String(length=255), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["attempt_id"], ["attempts.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
    )
    op.create_index(
        "ix_attempt_submit_events_attempt_id",
        "attempt_submit_events",
        ["attempt_id"],
    )
    op.create_index(
        "ix_attempt_submit_events_user_id",
        "attempt_submit_events",
        ["user_id"],
    )
    op.create_index(
        "ix_attempt_submit_events_created_at",
        "attempt_submit_events",
        ["created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_attempt_submit_events_created_at", table_name="attempt_submit_events")
    op.drop_index("ix_attempt_submit_events_user_id", table_name="attempt_submit_events")
    op.drop_index("ix_attempt_submit_events_attempt_id", table_name="attempt_submit_events")
    op.drop_table("attempt_submit_events")
