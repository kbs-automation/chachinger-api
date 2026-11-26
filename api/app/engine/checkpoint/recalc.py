"""Ordered recalculation of checkpoint decisions (no DB) for corrections."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.engine.checkpoint.decide import DecisionResult, decide_checkpoint
from app.engine.checkpoint.recovery import RecoveryInputs, RecoveryResult, compute_recovery, money


@dataclass(frozen=True, slots=True)
class CheckpointSnapshot:
    """Inputs needed to re-evaluate one checkpoint in chain order."""

    click_number: int
    settled_balance: Decimal
    coin_in: Decimal  # C used (server total when within tolerance)
    deposits: Decimal = Decimal("0")
    withdrawals: Decimal = Decimal("0")
    interval_deposits: Decimal = Decimal("0")
    interval_withdrawals: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class RecalcStep:
    click_number: int
    recovery: RecoveryResult
    decision: DecisionResult
    previous_balance: Decimal
    previous_coin_in: Decimal


def recalculate_chain(
    *,
    opening_balance: Decimal,
    snapshots: list[CheckpointSnapshot],
    poor_count_start: int = 0,
) -> list[RecalcStep]:
    """
    Recompute R/RI and decisions for checkpoints in click order.
    Each snapshot is the effective record for that click (one per click).
    """
    b0 = money(opening_balance)
    bp = b0
    cp = Decimal("0.00")
    poor = poor_count_start
    steps: list[RecalcStep] = []

    for snap in snapshots:
        recovery = compute_recovery(
            RecoveryInputs(
                b0=b0,
                b=money(snap.settled_balance),
                bp=bp,
                c=money(snap.coin_in),
                cp=cp,
                d=money(snap.deposits),
                w=money(snap.withdrawals),
                di=money(snap.interval_deposits),
                wi=money(snap.interval_withdrawals),
            )
        )
        decision = decide_checkpoint(
            r=recovery.r,
            ri=recovery.ri,
            poor_count_before=poor,
            needs_review=recovery.needs_review,
        )
        steps.append(
            RecalcStep(
                click_number=snap.click_number,
                recovery=recovery,
                decision=decision,
                previous_balance=bp,
                previous_coin_in=cp,
            )
        )
        if decision.decision != "NEEDS_REVIEW":
            poor = decision.poor_count_after
            bp = money(snap.settled_balance)
            cp = money(snap.coin_in)

    return steps
