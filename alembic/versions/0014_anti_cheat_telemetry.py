"""Anti-cheat silent telemetry: per-question blur/away tracking and user device logs.

Revision ID: 0014
Revises: 0013
Create Date: 2026-12-05
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014"
down_revision: str | Sequence[str] | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "answers",
        sa.Column("blur_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "answers",
        sa.Column("away_seconds", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "user_device_logs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("device_id", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("ip_address", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("user_agent", sa.String(length=256), nullable=False, server_default=""),
        sa.Column("event_type", sa.String(length=24), nullable=False, server_default="visit"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_user_device_logs_user_id", "user_device_logs", ["user_id"])
    op.create_index("ix_user_device_logs_device_id", "user_device_logs", ["device_id"])


def downgrade() -> None:
    op.drop_index("ix_user_device_logs_device_id", table_name="user_device_logs")
    op.drop_index("ix_user_device_logs_user_id", table_name="user_device_logs")
    op.drop_table("user_device_logs")

    op.drop_column("answers", "away_seconds")
    op.drop_column("answers", "blur_count")
