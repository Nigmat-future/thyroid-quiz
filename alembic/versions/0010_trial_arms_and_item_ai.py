"""Four-arm RCT trial arm on users and item-level AI assignment on attempts.

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0010"
down_revision: str | Sequence[str] | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("trial_arm", sa.String(length=24), nullable=True))
    op.add_column("attempts", sa.Column("ai_question_ids_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("attempts", "ai_question_ids_json")
    op.drop_column("users", "trial_arm")
