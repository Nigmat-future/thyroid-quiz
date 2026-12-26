"""Stratified permuted-block randomisation: per-stratum allocation sequence table.

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015"
down_revision: str | Sequence[str] | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trial_allocations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "method",
            sa.String(length=32),
            nullable=False,
            server_default="stratified_block_v1",
        ),
        sa.Column("stratum_key", sa.String(length=128), nullable=False),
        sa.Column("block_no", sa.Integer(), nullable=False),
        sa.Column("block_size", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("arm", sa.String(length=24), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False, server_default="open"),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=True,
        ),
        sa.Column("strata_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("assigned_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("stratum_key", "block_no", "position", name="uq_trial_alloc_slot"),
        sa.UniqueConstraint("user_id", name="uq_trial_alloc_user"),
    )
    op.create_index("ix_trial_allocations_stratum_key", "trial_allocations", ["stratum_key"])


def downgrade() -> None:
    op.drop_index("ix_trial_allocations_stratum_key", table_name="trial_allocations")
    op.drop_table("trial_allocations")
