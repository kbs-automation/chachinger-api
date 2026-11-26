"""Checkpoint due-click schedule (32, 48, 64, 80, then every +16)."""

from __future__ import annotations

FIXED_CHECKPOINTS: tuple[int, ...] = (32, 48, 64, 80)
INTERVAL_AFTER = 16


def is_checkpoint_click(click: int) -> bool:
    if click < 32:
        return False
    if click in FIXED_CHECKPOINTS:
        return True
    if click > FIXED_CHECKPOINTS[-1]:
        return (click - FIXED_CHECKPOINTS[-1]) % INTERVAL_AFTER == 0
    return False


def should_open_continuation_checkpoint(*, click: int, route_end_click: int) -> bool:
    """BK17 / endpoint: no continuation checkpoint when this click is the authorized end."""
    if not is_checkpoint_click(click):
        return False
    if click > route_end_click:
        return False
    if click == route_end_click:
        # Endpoint coincides with scheduled click → settle result, then play-complete or
        # hard-exit without a continuation checkpoint UI.
        return False
    return True


def previous_checkpoint_click(click: int) -> int | None:
    """Prior scheduled checkpoint click strictly before `click`, or None."""
    prior = [c for c in FIXED_CHECKPOINTS if c < click]
    if click > FIXED_CHECKPOINTS[-1]:
        c = FIXED_CHECKPOINTS[-1]
        while c + INTERVAL_AFTER < click:
            c += INTERVAL_AFTER
            prior.append(c)
    return prior[-1] if prior else None
