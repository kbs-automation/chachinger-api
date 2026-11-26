import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, utcnow

CHECKPOINT_STATUSES = ("pending", "accepted", "needs_review", "superseded")
CHECKPOINT_DECISIONS = (
    "CONTINUE",
    "WATCH_CONTINUE",
    "HARD_EXIT",
    "NEEDS_REVIEW",
)


class Checkpoint(Base):
    __tablename__ = "checkpoints"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','accepted','needs_review','superseded')",
            name="checkpoint_status_valid",
        ),
        CheckConstraint(
            "decision IS NULL OR decision IN "
            "('CONTINUE','WATCH_CONTINUE','HARD_EXIT','NEEDS_REVIEW')",
            name="checkpoint_decision_valid",
        ),
        CheckConstraint("click_number > 0", name="checkpoint_click_positive"),
        CheckConstraint("version >= 1", name="checkpoint_version_positive"),
        UniqueConstraint(
            "play_id",
            "click_number",
            "version",
            name="uq_checkpoints_play_click_version",
        ),
        Index(
            "uq_checkpoints_one_open_per_play",
            "play_id",
            unique=True,
            postgresql_where=text("status IN ('pending','needs_review')"),
            sqlite_where=text("status IN ('pending','needs_review')"),
        ),
        Index("ix_checkpoints_play_click", "play_id", "click_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    play_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("plays.id"), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("users.id"), nullable=False)
    click_number: Mapped[int] = mapped_column(Integer, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")

    # Snapshot inputs
    opening_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    settled_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    previous_balance: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    client_coin_in: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    recorded_coin_in: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    coin_in_used: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    previous_coin_in: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    deposits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    withdrawals: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    interval_deposits: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )
    interval_withdrawals: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0"), server_default="0"
    )

    # Outputs
    cumulative_recovery: Mapped[Decimal | None] = mapped_column(Numeric(18, 10))
    interval_recovery: Mapped[Decimal | None] = mapped_column(Numeric(18, 10))
    interval_coin_in: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    decision: Mapped[str | None] = mapped_column(String(20))
    poor_count_before: Mapped[int | None] = mapped_column(Integer)
    poor_count_after: Mapped[int | None] = mapped_column(Integer)
    review_reason: Mapped[str | None] = mapped_column(String(80))

    # Idempotency / corrections
    client_request_id: Mapped[str | None] = mapped_column(String(64))
    supersedes_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("checkpoints.id"))
    correction_reason: Mapped[str | None] = mapped_column(Text)
    corrected_by_user_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, ForeignKey("users.id"))

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cleared_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
