"""Unit tests for checkpoint schedule, recovery formulas, and poor-count decisions."""

from decimal import Decimal

import pytest

from app.engine.checkpoint.decide import (
    DECISION_CONTINUE,
    DECISION_HARD_EXIT,
    DECISION_NEEDS_REVIEW,
    DECISION_WATCH,
    decide_checkpoint,
)
from app.engine.checkpoint.recovery import RecoveryInputs, compute_recovery, within_coin_in_tolerance
from app.engine.checkpoint.schedule import (
    is_checkpoint_click,
    should_open_continuation_checkpoint,
)


@pytest.mark.parametrize(
    "click,expected",
    [
        (31, False),
        (32, True),
        (48, True),
        (64, True),
        (80, True),
        (96, True),
        (112, True),
        (40, False),
        (81, False),
    ],
)
def test_checkpoint_schedule(click: int, expected: bool) -> None:
    assert is_checkpoint_click(click) is expected


def test_bk17_no_continuation_at_endpoint() -> None:
    assert should_open_continuation_checkpoint(click=32, route_end_click=31) is False
    assert should_open_continuation_checkpoint(click=32, route_end_click=32) is False
    assert should_open_continuation_checkpoint(click=32, route_end_click=70) is True


def test_recovery_first_checkpoint_pass() -> None:
    # B0=1000, B=920, C=160 → R = (920-1000+160)/160 = 0.5? Wait contract sample R=0.675
    # R = (B - B0 - D + W + C) / C = (920 - 1000 - 0 + 0 + 160) / 160 = 80/160 = 0.5
    # Contract sample says 0.675 — that needs B higher: (B-1000+160)/160=0.675 → B-840=108 → B=948
    # Use: B=948 → (948-1000+160)/160 = 108/160 = 0.675
    result = compute_recovery(
        RecoveryInputs(
            b0=Decimal("1000"),
            b=Decimal("948"),
            bp=Decimal("1000"),
            c=Decimal("160"),
            cp=Decimal("0"),
        )
    )
    assert result.needs_review is False
    assert result.r is not None and result.ri is not None
    assert abs(result.r - Decimal("0.675")) < Decimal("0.0001")
    assert abs(result.ri - Decimal("0.675")) < Decimal("0.0001")


def test_recovery_with_deposit_not_counted_as_recovery() -> None:
    # Same as pass case but +100 deposit: numerator drops by D
    result = compute_recovery(
        RecoveryInputs(
            b0=Decimal("1000"),
            b=Decimal("1048"),
            bp=Decimal("1000"),
            c=Decimal("160"),
            cp=Decimal("0"),
            d=Decimal("100"),
            di=Decimal("100"),
        )
    )
    assert result.r is not None
    assert abs(result.r - Decimal("0.675")) < Decimal("0.0001")


def test_invalid_denominator_needs_review() -> None:
    result = compute_recovery(
        RecoveryInputs(
            b0=Decimal("1000"),
            b=Decimal("1000"),
            bp=Decimal("1000"),
            c=Decimal("0"),
            cp=Decimal("0"),
        )
    )
    assert result.needs_review is True
    assert result.r is None


def test_coin_in_tolerance() -> None:
    assert within_coin_in_tolerance(Decimal("160.00"), Decimal("160.01"))
    assert not within_coin_in_tolerance(Decimal("160.00"), Decimal("160.02"))


def test_decide_continue_resets_poor_count() -> None:
    d = decide_checkpoint(
        r=Decimal("0.70"), ri=Decimal("0.40"), poor_count_before=2
    )
    assert d.decision == DECISION_CONTINUE
    assert d.poor_count_after == 0


def test_decide_first_poor_is_watch() -> None:
    d = decide_checkpoint(
        r=Decimal("0.50"), ri=Decimal("0.40"), poor_count_before=0
    )
    assert d.decision == DECISION_WATCH
    assert d.poor_count_after == 1


def test_decide_second_poor_interval_fail_hard_exit() -> None:
    d = decide_checkpoint(
        r=Decimal("0.50"), ri=Decimal("0.40"), poor_count_before=1
    )
    assert d.decision == DECISION_HARD_EXIT
    assert d.poor_count_after == 2


def test_decide_second_poor_interval_pass_watch() -> None:
    d = decide_checkpoint(
        r=Decimal("0.50"), ri=Decimal("0.70"), poor_count_before=1
    )
    assert d.decision == DECISION_WATCH
    assert d.poor_count_after == 2


def test_decide_needs_review() -> None:
    d = decide_checkpoint(r=None, ri=None, poor_count_before=0, needs_review=True)
    assert d.decision == DECISION_NEEDS_REVIEW
    assert d.poor_count_after == 0
