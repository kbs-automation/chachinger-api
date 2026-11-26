"""Recovery formulas R and RI (decimal-safe; threshold compared before rounding)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

CENTS = Decimal("0.01")
THRESHOLD = Decimal("0.65")
COIN_IN_TOLERANCE = Decimal("0.01")


@dataclass(frozen=True, slots=True)
class RecoveryInputs:
    b0: Decimal
    b: Decimal
    bp: Decimal
    c: Decimal
    cp: Decimal
    d: Decimal = Decimal("0")
    w: Decimal = Decimal("0")
    di: Decimal = Decimal("0")
    wi: Decimal = Decimal("0")


@dataclass(frozen=True, slots=True)
class RecoveryResult:
    r: Decimal | None
    ri: Decimal | None
    ci: Decimal
    needs_review: bool
    review_reason: str | None = None


def money(value: Decimal | int | str | float) -> Decimal:
    return Decimal(str(value)).quantize(CENTS)


def coin_in_discrepancy(client_c: Decimal, recorded_c: Decimal) -> Decimal:
    return abs(money(client_c) - money(recorded_c))


def within_coin_in_tolerance(client_c: Decimal, recorded_c: Decimal) -> bool:
    return coin_in_discrepancy(client_c, recorded_c) <= COIN_IN_TOLERANCE


def compute_recovery(inputs: RecoveryInputs) -> RecoveryResult:
    """Compute unrounded R and RI. Invalid denominators → needs_review."""
    c = money(inputs.c)
    cp = money(inputs.cp)
    ci = money(c - cp)
    if c <= 0:
        return RecoveryResult(
            r=None,
            ri=None,
            ci=ci,
            needs_review=True,
            review_reason="invalid_cumulative_coin_in",
        )
    if ci <= 0:
        return RecoveryResult(
            r=None,
            ri=None,
            ci=ci,
            needs_review=True,
            review_reason="invalid_interval_coin_in",
        )

    b0 = money(inputs.b0)
    b = money(inputs.b)
    bp = money(inputs.bp)
    d = money(inputs.d)
    w = money(inputs.w)
    di = money(inputs.di)
    wi = money(inputs.wi)

    # R = (B − B0 − D + W + C) / C
    r = (b - b0 - d + w + c) / c
    # RI = (B − BP − DI + WI + CI) / CI
    ri = (b - bp - di + wi + ci) / ci
    return RecoveryResult(r=r, ri=ri, ci=ci, needs_review=False)
