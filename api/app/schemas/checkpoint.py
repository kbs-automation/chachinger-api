from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field


class CheckpointGetResponse(BaseModel):
    pending: bool
    status: str  # none | pending | needs_review | committed
    checkpoint_id: UUID | None = None
    click_number: int | None = None
    interval_from_click: int | None = None
    interval_to_click: int | None = None
    B0: Decimal | None = None
    BP: Decimal | None = None
    CP: Decimal | None = None
    recorded_coin_in: Decimal | None = None
    submitted_coin_in: Decimal | None = None
    tolerance: Decimal | None = None
    review_code: str | None = None
    poor_count: int = 0
    route_end_click: int | None = None
    click_cap: int | None = None
    required_fields: list[str] | None = None
    optional_fields: list[str] | None = None
    message: str | None = None
    spins_blocked: bool = False


class CheckpointSubmitRequest(BaseModel):
    checkpoint_id: UUID
    settled_balance: Decimal = Field(..., decimal_places=2)
    actual_coin_in_cumulative: Decimal = Field(..., ge=0, decimal_places=2)
    deposits: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    withdrawals: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    interval_deposits: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    interval_withdrawals: Decimal = Field(default=Decimal("0"), ge=0, decimal_places=2)
    idempotency_key: str | None = Field(default=None, max_length=64)
    correction_reason: str | None = Field(default=None, max_length=500)
    # Versioned correction of a committed checkpoint (original preserved as superseded).
    correction_of_checkpoint_id: UUID | None = None


class CheckpointSubmitResponse(BaseModel):
    status: str  # committed | needs_review
    checkpoint_id: UUID
    click_number: int
    outcome: str  # continue | watch_continue | hard_exit | needs_review
    B0: Decimal
    B: Decimal
    C: Decimal | None = None
    D: Decimal = Decimal("0")
    W: Decimal = Decimal("0")
    BP: Decimal
    CP: Decimal
    CI: Decimal | None = None
    DI: Decimal = Decimal("0")
    WI: Decimal = Decimal("0")
    R: Decimal | None = None
    RI: Decimal | None = None
    threshold: Decimal = Decimal("0.65")
    poor_count: int
    spins_blocked: bool
    route_extended: bool = False
    wager_authority_restored: bool = False
    wager_ceiling_changed: bool = False
    review_code: str | None = None
    recorded_coin_in: Decimal | None = None
    submitted_coin_in: Decimal | None = None
    tolerance: Decimal | None = None
    message: str | None = None
    guidance_only: bool = False
    version: int | None = None
    supersedes_id: UUID | None = None
    correction_reason: str | None = None
