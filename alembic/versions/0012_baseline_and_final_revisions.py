"""Teaching site: participant baseline questionnaire & final-answer revision history.

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-04
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("baseline_completed_at", sa.DateTime(), nullable=True))

    op.create_table(
        "user_baselines",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("consent_confirmed", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("consent_items_json", sa.Text(), nullable=False, server_default="{}"),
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
        sa.UniqueConstraint("user_id", name="uq_user_baselines_user_id"),
    )
    op.create_index("ix_user_baselines_user_id", "user_baselines", ["user_id"], unique=True)

    op.create_table(
        "answer_final_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "answer_id",
            sa.Integer(),
            sa.ForeignKey("answers.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "attempt_id",
            sa.Integer(),
            sa.ForeignKey("attempts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "question_id",
            sa.Integer(),
            sa.ForeignKey("questions.id"),
            nullable=False,
        ),
        sa.Column("revision_no", sa.Integer(), nullable=False),
        sa.Column("previous_answer_text", sa.Text(), nullable=True),
        sa.Column("answer_text", sa.Text(), nullable=False),
        sa.Column(
            "confirmed_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_answer_final_revisions_answer_id", "answer_final_revisions", ["answer_id"])
    op.create_index(
        "ix_answer_final_revisions_attempt_id", "answer_final_revisions", ["attempt_id"]
    )
    op.create_index(
        "ix_answer_final_revisions_question_id", "answer_final_revisions", ["question_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_answer_final_revisions_question_id", table_name="answer_final_revisions")
    op.drop_index("ix_answer_final_revisions_attempt_id", table_name="answer_final_revisions")
    op.drop_index("ix_answer_final_revisions_answer_id", table_name="answer_final_revisions")
    op.drop_table("answer_final_revisions")

    op.drop_index("ix_user_baselines_user_id", table_name="user_baselines")
    op.drop_table("user_baselines")

    op.drop_column("users", "baseline_completed_at")
