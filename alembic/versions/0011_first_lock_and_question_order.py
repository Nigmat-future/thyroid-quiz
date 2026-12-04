"""Teaching site: lock time of the first answer and per-attempt question order.

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-28
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "0011"
down_revision: str | Sequence[str] | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("answers", sa.Column("first_locked_at", sa.DateTime(), nullable=True))
    op.add_column("attempts", sa.Column("question_order_json", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("attempts", "question_order_json")
    op.drop_column("answers", "first_locked_at")
