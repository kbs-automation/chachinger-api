"""Checkpoint pending/accepted state, play opening_balance and poor_count.

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-26
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("plays", sa.Column("opening_balance", sa.Numeric(12, 2), nullable=True))
    op.add_column(
        "plays",
        sa.Column("poor_count", sa.Integer(), nullable=False, server_default="0"),
    )

    op.create_table(
        "checkpoints",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("play_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("click_number", sa.Integer(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("opening_balance", sa.Numeric(12, 2), nullable=False),
        sa.Column("settled_balance", sa.Numeric(12, 2), nullable=False),
        sa.Column("previous_balance", sa.Numeric(12, 2), nullable=False),
        sa.Column("client_coin_in", sa.Numeric(12, 2), nullable=True),
        sa.Column("recorded_coin_in", sa.Numeric(12, 2), nullable=False),
        sa.Column("coin_in_used", sa.Numeric(12, 2), nullable=True),
        sa.Column("previous_coin_in", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("deposits", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("withdrawals", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("interval_deposits", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("interval_withdrawals", sa.Numeric(12, 2), nullable=False, server_default="0"),
        sa.Column("cumulative_recovery", sa.Numeric(18, 10), nullable=True),
        sa.Column("interval_recovery", sa.Numeric(18, 10), nullable=True),
        sa.Column("interval_coin_in", sa.Numeric(12, 2), nullable=True),
        sa.Column("decision", sa.String(length=20), nullable=True),
        sa.Column("poor_count_before", sa.Integer(), nullable=True),
        sa.Column("poor_count_after", sa.Integer(), nullable=True),
        sa.Column("review_reason", sa.String(length=80), nullable=True),
        sa.Column("client_request_id", sa.String(length=64), nullable=True),
        sa.Column("supersedes_id", sa.Uuid(), nullable=True),
        sa.Column("correction_reason", sa.Text(), nullable=True),
        sa.Column("corrected_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["play_id"], ["plays.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["supersedes_id"], ["checkpoints.id"]),
        sa.ForeignKeyConstraint(["corrected_by_user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "play_id", "click_number", "version", name="uq_checkpoints_play_click_version"
        ),
        sa.CheckConstraint(
            "status IN ('pending','accepted','needs_review','superseded')",
            name="checkpoint_status_valid",
        ),
        sa.CheckConstraint(
            "decision IS NULL OR decision IN "
            "('CONTINUE','WATCH_CONTINUE','HARD_EXIT','NEEDS_REVIEW')",
            name="checkpoint_decision_valid",
        ),
        sa.CheckConstraint("click_number > 0", name="checkpoint_click_positive"),
        sa.CheckConstraint("version >= 1", name="checkpoint_version_positive"),
    )
    op.create_index("ix_checkpoints_play_click", "checkpoints", ["play_id", "click_number"])
    op.create_index(
        "uq_checkpoints_one_open_per_play",
        "checkpoints",
        ["play_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('pending','needs_review')"),
        sqlite_where=sa.text("status IN ('pending','needs_review')"),
    )


def downgrade() -> None:
    op.drop_index("uq_checkpoints_one_open_per_play", table_name="checkpoints")
    op.drop_index("ix_checkpoints_play_click", table_name="checkpoints")
    op.drop_table("checkpoints")
    op.drop_column("plays", "poor_count")
    op.drop_column("plays", "opening_balance")
