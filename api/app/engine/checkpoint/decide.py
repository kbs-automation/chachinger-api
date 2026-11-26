"""Poor-count timing and CONTINUE / WATCH–CONTINUE / HARD EXIT decisions."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from app.engine.checkpoint.recovery import THRESHOLD

DECISION_CONTINUE = "CONTINUE"
DECISION_WATCH = "WATCH_CONTINUE"
DECISION_HARD_EXIT = "HARD_EXIT"
DECISION_NEEDS_REVIEW = "NEEDS_REVIEW"


@dataclass(frozen=True, slots=True)
class DecisionResult:
    decision: str
    poor_count_before: int
    poor_count_after: int
    r_passes: bool | None
    ri_passes: bool | None


def passes_threshold(value: Decimal | None) -> bool | None:
    if value is None:
        return None
    return value >= THRESHOLD


def decide_checkpoint(
    *,
    r: Decimal | None,
    ri: Decimal | None,
    poor_count_before: int,
    needs_review: bool = False,
) -> DecisionResult:
    """
    Increment-then-decide when cumulative recovery is poor.
    Pass resets poor_count to 0 → CONTINUE.
    """
    if needs_review or r is None or ri is None:
        return DecisionResult(
            decision=DECISION_NEEDS_REVIEW,
            poor_count_before=poor_count_before,
            poor_count_after=poor_count_before,
            r_passes=None,
            ri_passes=None,
        )

    r_ok = r >= THRESHOLD
    ri_ok = ri >= THRESHOLD

    if r_ok:
        return DecisionResult(
            decision=DECISION_CONTINUE,
            poor_count_before=poor_count_before,
            poor_count_after=0,
            r_passes=True,
            ri_passes=ri_ok,
        )

    # Poor cumulative: increment once, then decide with updated count
    poor_after = poor_count_before + 1
    if poor_after == 1:
        decision = DECISION_WATCH
    elif not ri_ok:
        decision = DECISION_HARD_EXIT
    else:
        decision = DECISION_WATCH

    return DecisionResult(
        decision=decision,
        poor_count_before=poor_count_before,
        poor_count_after=poor_after,
        r_passes=False,
        ri_passes=ri_ok,
    )
