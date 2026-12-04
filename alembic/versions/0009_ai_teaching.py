"""AI teaching assessment: attempt mode, AI suggestions, pre-AI answer snapshot

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-22
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "attempts",
        sa.Column("mode", sa.String(length=16), nullable=False, server_default="independent"),
    )
    op.add_column("answers", sa.Column("pre_ai_answer_text", sa.Text(), nullable=True))
    op.add_column("answers", sa.Column("ai_revealed_at", sa.DateTime(), nullable=True))
    op.add_column("answers", sa.Column("ai_final_at", sa.DateTime(), nullable=True))
    op.add_column(
        "answers",
        sa.Column("ai_disagree_reason", sa.Text(), nullable=False, server_default=""),
    )
    op.create_table(
        "ai_suggestions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("suggested_label", sa.String(length=64), nullable=False),
        sa.Column("confidence_level", sa.String(length=16), nullable=False, server_default=""),
        sa.Column("probabilities_json", sa.Text(), nullable=True),
        sa.Column("features_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column("rationale", sa.Text(), nullable=False, server_default=""),
        sa.Column("source_kind", sa.String(length=16), nullable=False, server_default="llm"),
        sa.Column("model_name", sa.String(length=128), nullable=False, server_default=""),
        sa.Column("prompt_version", sa.String(length=64), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"]),
    )
    op.create_index(
        "ix_ai_suggestions_question_id", "ai_suggestions", ["question_id"], unique=True
    )


def downgrade() -> None:
    op.drop_index("ix_ai_suggestions_question_id", table_name="ai_suggestions")
    op.drop_table("ai_suggestions")
    op.drop_column("answers", "ai_disagree_reason")
    op.drop_column("answers", "ai_final_at")
    op.drop_column("answers", "ai_revealed_at")
    op.drop_column("answers", "pre_ai_answer_text")
    op.drop_column("attempts", "mode")
