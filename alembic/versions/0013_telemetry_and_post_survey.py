"""Teaching site: zoom/split-time telemetry on answers and post-training survey.

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("post_training_completed_at", sa.DateTime(), nullable=True))

    op.add_column(
        "answers",
        sa.Column("pre_ai_time_seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "answers",
        sa.Column("post_ai_time_seconds", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "answers",
        sa.Column("zoom_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "answers",
        sa.Column("pre_ai_zoom_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "answers",
        sa.Column("post_ai_zoom_count", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "user_post_surveys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("user_id", name="uq_user_post_surveys_user_id"),
    )
    op.create_index("ix_user_post_surveys_user_id", "user_post_surveys", ["user_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_user_post_surveys_user_id", table_name="user_post_surveys")
    op.drop_table("user_post_surveys")

    op.drop_column("answers", "post_ai_zoom_count")
    op.drop_column("answers", "pre_ai_zoom_count")
    op.drop_column("answers", "zoom_count")
    op.drop_column("answers", "post_ai_time_seconds")
    op.drop_column("answers", "pre_ai_time_seconds")

    op.drop_column("users", "post_training_completed_at")
