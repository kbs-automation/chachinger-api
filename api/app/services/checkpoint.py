"""Checkpoint lifecycle: open after due clicks, submit recovery, corrections, block spins."""

from __future__ import annotations

import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.checkpoint import (
    COIN_IN_TOLERANCE,
    DECISION_CONTINUE,
    DECISION_HARD_EXIT,
    DECISION_NEEDS_REVIEW,
    DECISION_WATCH,
    THRESHOLD,
    CheckpointSnapshot,
    RecoveryInputs,
    compute_recovery,
    decide_checkpoint,
    money,
    previous_checkpoint_click,
    recalculate_chain,
    should_open_continuation_checkpoint,
    within_coin_in_tolerance,
)
from app.models import Checkpoint, Play, Spin
from app.models.base import utcnow
from app.models.session import GameSession
from app.services.errors import DomainError

OPEN_STATUSES = ("pending", "needs_review")

_OUTCOME_MAP = {
    DECISION_CONTINUE: "continue",
    DECISION_WATCH: "watch_continue",
    DECISION_HARD_EXIT: "hard_exit",
    DECISION_NEEDS_REVIEW: "needs_review",
}


async def recorded_coin_in_through(db: AsyncSession, play_id: uuid.UUID, click: int) -> Decimal:
    total = await db.scalar(
        select(func.coalesce(func.sum(Spin.bet_amount), 0)).where(
            Spin.play_id == play_id,
            Spin.click_number <= click,
        )
    )
    return money(total or 0)


async def get_open_checkpoint(db: AsyncSession, play_id: uuid.UUID) -> Checkpoint | None:
    return await db.scalar(
        select(Checkpoint)
        .where(Checkpoint.play_id == play_id, Checkpoint.status.in_(OPEN_STATUSES))
        .with_for_update()
    )


async def require_no_open_checkpoint(db: AsyncSession, play: Play) -> None:
    open_cp = await get_open_checkpoint(db, play.id)
    if open_cp is None:
        return
    code = "checkpoint_needs_review" if open_cp.status == "needs_review" else "checkpoint_required"
    raise DomainError(
        409,
        code,
        "Clear the pending checkpoint before the next spin",
        extra={
            "checkpoint_id": str(open_cp.id),
            "click_number": open_cp.click_number,
            "status": open_cp.status,
        },
    )


async def latest_accepted(db: AsyncSession, play_id: uuid.UUID) -> Checkpoint | None:
    return await db.scalar(
        select(Checkpoint)
        .where(Checkpoint.play_id == play_id, Checkpoint.status == "accepted")
        .order_by(Checkpoint.click_number.desc(), Checkpoint.version.desc())
        .limit(1)
    )


async def effective_accepted_ordered(db: AsyncSession, play_id: uuid.UUID) -> list[Checkpoint]:
    """Current accepted versions only (one per click), ascending click order."""
    rows = (
        await db.scalars(
            select(Checkpoint)
            .where(Checkpoint.play_id == play_id, Checkpoint.status == "accepted")
            .order_by(Checkpoint.click_number.asc(), Checkpoint.version.desc())
        )
    ).all()
    by_click: dict[int, Checkpoint] = {}
    for row in rows:
        if row.click_number not in by_click:
            by_click[row.click_number] = row
    return [by_click[c] for c in sorted(by_click)]


async def max_version_for_click(db: AsyncSession, play_id: uuid.UUID, click: int) -> int:
    value = await db.scalar(
        select(func.coalesce(func.max(Checkpoint.version), 0)).where(
            Checkpoint.play_id == play_id,
            Checkpoint.click_number == click,
        )
    )
    return int(value or 0)


async def maybe_open_after_result(
    db: AsyncSession,
    play: Play,
    session: GameSession,
    *,
    click: int,
    qualifying: bool,
) -> Checkpoint | None:
    """Open a pending checkpoint when a due click settles and route continues."""
    if qualifying or play.status != "active":
        return None
    if not should_open_continuation_checkpoint(click=click, route_end_click=play.click_cap):
        return None
    existing = await get_open_checkpoint(db, play.id)
    if existing is not None:
        return existing
    same_click = await db.scalar(
        select(Checkpoint).where(
            Checkpoint.play_id == play.id,
            Checkpoint.click_number == click,
            Checkpoint.status.in_(("pending", "needs_review", "accepted")),
        )
    )
    if same_click is not None:
        return same_click if same_click.status in OPEN_STATUSES else None

    opening = money(
        play.opening_balance if play.opening_balance is not None else session.current_balance
    )
    if play.opening_balance is None:
        play.opening_balance = opening

    prior = await latest_accepted(db, play.id)
    previous_balance = money(prior.settled_balance) if prior else opening
    previous_coin_in = (
        money(prior.coin_in_used or prior.recorded_coin_in) if prior else Decimal("0.00")
    )
    recorded = await recorded_coin_in_through(db, play.id, click)

    cp = Checkpoint(
        play_id=play.id,
        user_id=play.user_id,
        click_number=click,
        version=1,
        status="pending",
        opening_balance=opening,
        settled_balance=money(session.current_balance),
        previous_balance=previous_balance,
        recorded_coin_in=recorded,
        previous_coin_in=previous_coin_in,
    )
    db.add(cp)
    await db.flush()
    return cp


def build_get_response(play: Play, open_cp: Checkpoint | None) -> dict:
    if open_cp is None:
        return {
            "pending": False,
            "status": "none",
            "checkpoint_id": None,
            "poor_count": play.poor_count,
            "spins_blocked": False,
        }

    prior_click = previous_checkpoint_click(open_cp.click_number)
    interval_from = 1 if prior_click is None else prior_click + 1
    base = {
        "pending": True,
        "status": open_cp.status if open_cp.status != "accepted" else "committed",
        "checkpoint_id": open_cp.id,
        "click_number": open_cp.click_number,
        "interval_from_click": interval_from,
        "interval_to_click": open_cp.click_number,
        "B0": open_cp.opening_balance,
        "BP": open_cp.previous_balance,
        "CP": open_cp.previous_coin_in,
        "recorded_coin_in": open_cp.recorded_coin_in,
        "poor_count": play.poor_count,
        "route_end_click": play.click_cap,
        "click_cap": play.click_cap,
        "spins_blocked": True,
    }
    if open_cp.status == "needs_review":
        base.update(
            {
                "review_code": open_cp.review_reason,
                "submitted_coin_in": open_cp.client_coin_in,
                "tolerance": COIN_IN_TOLERANCE,
                "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved.",
            }
        )
    else:
        base.update(
            {
                "required_fields": ["settled_balance", "actual_coin_in_cumulative"],
                "optional_fields": [
                    "deposits",
                    "withdrawals",
                    "interval_deposits",
                    "interval_withdrawals",
                ],
                "message": f"Checkpoint due after click {open_cp.click_number}.",
            }
        )
    return base


def build_submit_response(play: Play, cp: Checkpoint) -> dict:
    outcome = _OUTCOME_MAP.get(cp.decision or "", "needs_review")
    base = {
        "status": "needs_review" if cp.status == "needs_review" else "committed",
        "checkpoint_id": cp.id,
        "click_number": cp.click_number,
        "outcome": outcome if cp.status != "needs_review" else "needs_review",
        "B0": cp.opening_balance,
        "B": cp.settled_balance,
        "C": None if cp.status == "needs_review" else cp.coin_in_used,
        "D": cp.deposits,
        "W": cp.withdrawals,
        "BP": cp.previous_balance,
        "CP": cp.previous_coin_in,
        "CI": None if cp.status == "needs_review" else cp.interval_coin_in,
        "DI": cp.interval_deposits,
        "WI": cp.interval_withdrawals,
        "R": None if cp.status == "needs_review" else cp.cumulative_recovery,
        "RI": None if cp.status == "needs_review" else cp.interval_recovery,
        "threshold": THRESHOLD,
        "poor_count": play.poor_count,
        "spins_blocked": cp.status == "needs_review"
        or (play.status == "active" and cp.status in OPEN_STATUSES),
        "route_extended": False,
        "wager_authority_restored": False,
        "wager_ceiling_changed": False,
        "guidance_only": cp.decision == DECISION_WATCH and cp.status == "accepted",
        "version": cp.version,
        "supersedes_id": cp.supersedes_id,
        "correction_reason": cp.correction_reason,
    }
    if cp.status == "needs_review":
        base.update(
            {
                "spins_blocked": True,
                "review_code": cp.review_reason,
                "recorded_coin_in": cp.recorded_coin_in,
                "submitted_coin_in": cp.client_coin_in,
                "tolerance": COIN_IN_TOLERANCE,
                "message": "CHECK-IN NEEDS REVIEW. Hold clearance until resolved.",
            }
        )
    else:
        base["spins_blocked"] = False
        base["message"] = None
    return base


async def get_checkpoint_state(db: AsyncSession, play: Play) -> dict:
    open_cp = await db.scalar(
        select(Checkpoint).where(
            Checkpoint.play_id == play.id, Checkpoint.status.in_(OPEN_STATUSES)
        )
    )
    return build_get_response(play, open_cp)


def _apply_decision_fields(cp: Checkpoint, *, recovery, decision) -> None:
    cp.cumulative_recovery = recovery.r
    cp.interval_recovery = recovery.ri
    cp.interval_coin_in = recovery.ci
    cp.poor_count_before = decision.poor_count_before
    cp.poor_count_after = decision.poor_count_after
    cp.decision = decision.decision
    if decision.decision == DECISION_NEEDS_REVIEW:
        cp.status = "needs_review"
        cp.review_reason = recovery.review_reason or "invalid_denominator"
        cp.accepted_at = None
        cp.cleared_at = None
    else:
        cp.status = "accepted"
        cp.review_reason = None
        cp.accepted_at = utcnow()
        cp.cleared_at = utcnow()


async def _sync_play_after_chain(
    db: AsyncSession,
    play: Play,
    session: GameSession,
    *,
    effective: list[Checkpoint],
) -> None:
    """Update poor_count and hard-exit / restore from effective accepted chain."""
    if not effective:
        play.poor_count = 0
        return

    last = effective[-1]
    play.poor_count = last.poor_count_after or 0
    has_hard_exit = any(c.decision == DECISION_HARD_EXIT for c in effective)

    if has_hard_exit:
        if play.status == "active":
            from app.services import engine as engine_svc

            await engine_svc.hard_exit_play(db, play, session, reason="checkpoint_hard_exit")
        return

    # Correction may clear a checkpoint-driven hard exit when endpoint not reached.
    if (
        play.status == "hard_exit"
        and play.result_type == "hard_exit"
        and play.total_clicks < play.click_cap
    ):
        play.status = "active"
        play.result_type = None
        play.ended_at = None
        if session.status == "hard_exit":
            session.status = "active"
            session.ended_at = None
            session.execution_grade = None


async def _refresh_open_anchor(db: AsyncSession, play: Play) -> None:
    """After correction, refresh BP/CP on any open pending from latest accepted."""
    open_cp = await get_open_checkpoint(db, play.id)
    if open_cp is None:
        return
    prior = await latest_accepted(db, play.id)
    opening = money(play.opening_balance or open_cp.opening_balance)
    open_cp.previous_balance = money(prior.settled_balance) if prior else opening
    open_cp.previous_coin_in = (
        money(prior.coin_in_used or prior.recorded_coin_in) if prior else Decimal("0.00")
    )


async def correct_checkpoint(
    db: AsyncSession,
    play: Play,
    session: GameSession,
    *,
    correction_of_checkpoint_id: uuid.UUID,
    client_coin_in: Decimal,
    settled_balance: Decimal,
    deposits: Decimal = Decimal("0"),
    withdrawals: Decimal = Decimal("0"),
    interval_deposits: Decimal = Decimal("0"),
    interval_withdrawals: Decimal = Decimal("0"),
    client_request_id: str | None = None,
    correction_reason: str,
    correcting_user_id: uuid.UUID,
) -> Checkpoint:
    """
    Versioned correction: preserve original, write new version, recalculate downstream
    in order. Same checkpoint click is not double-counted in poor_count.
    """
    if not correction_reason.strip():
        raise DomainError(422, "correction_reason_required", "correction_reason is required")
    if not client_request_id:
        raise DomainError(
            422,
            "idempotency_key_required",
            "Versioned corrections require a new idempotency_key",
        )

    # Idempotent replay of this correction key
    prior_by_key = await db.scalar(
        select(Checkpoint).where(
            Checkpoint.play_id == play.id,
            Checkpoint.client_request_id == client_request_id,
        )
    )
    if prior_by_key is not None:
        if prior_by_key.supersedes_id != correction_of_checkpoint_id:
            raise DomainError(
                409,
                "idempotency_conflict",
                "idempotency_key was reused with a different body",
            )
        return prior_by_key

    original = await db.scalar(
        select(Checkpoint)
        .where(Checkpoint.id == correction_of_checkpoint_id, Checkpoint.play_id == play.id)
        .with_for_update()
    )
    if original is None:
        raise DomainError(404, "checkpoint_not_found", "Checkpoint to correct was not found")
    if original.status == "superseded":
        raise DomainError(
            409,
            "checkpoint_already_superseded",
            "Correct the current accepted version for this click",
            extra={"click_number": original.click_number},
        )
    if original.status != "accepted":
        raise DomainError(
            409,
            "checkpoint_not_committed",
            "Only committed checkpoints can be version-corrected",
            extra={"status": original.status},
        )

    client_c = money(client_coin_in)
    recorded = await recorded_coin_in_through(db, play.id, original.click_number)
    if not within_coin_in_tolerance(client_c, recorded):
        raise DomainError(
            409,
            "coin_in_mismatch",
            "Corrected coin-in is outside tolerance of recorded total",
            extra={
                "recorded_coin_in": str(recorded),
                "submitted_coin_in": str(client_c),
                "tolerance": str(COIN_IN_TOLERANCE),
            },
        )

    chain = await effective_accepted_ordered(db, play.id)
    try:
        start_idx = next(i for i, c in enumerate(chain) if c.id == original.id)
    except StopIteration:
        raise DomainError(
            409,
            "checkpoint_not_current",
            "Checkpoint is not the current accepted version for its click",
        ) from None

    opening = money(play.opening_balance if play.opening_balance is not None else original.opening_balance)
    # Snapshots: unchanged before start; corrected target; prior inputs for downstream
    snapshots: list[CheckpointSnapshot] = []
    for i, c in enumerate(chain):
        if i < start_idx:
            continue
        if i == start_idx:
            snapshots.append(
                CheckpointSnapshot(
                    click_number=c.click_number,
                    settled_balance=money(settled_balance),
                    coin_in=recorded,
                    deposits=money(deposits),
                    withdrawals=money(withdrawals),
                    interval_deposits=money(interval_deposits),
                    interval_withdrawals=money(interval_withdrawals),
                )
            )
        else:
            snapshots.append(
                CheckpointSnapshot(
                    click_number=c.click_number,
                    settled_balance=money(c.settled_balance),
                    coin_in=money(c.coin_in_used or c.recorded_coin_in),
                    deposits=money(c.deposits),
                    withdrawals=money(c.withdrawals),
                    interval_deposits=money(c.interval_deposits),
                    interval_withdrawals=money(c.interval_withdrawals),
                )
            )

    # Poor count entering the corrected click = after of prior effective, else 0
    poor_start = 0
    if start_idx > 0:
        poor_start = chain[start_idx - 1].poor_count_after or 0

    steps = recalculate_chain(
        opening_balance=opening,
        snapshots=snapshots,
        poor_count_start=poor_start,
    )
    if any(s.decision.decision == DECISION_NEEDS_REVIEW for s in steps):
        raise DomainError(
            409,
            "correction_needs_review",
            "Correction produced an invalid recovery denominator; fix inputs and retry",
        )

    # Supersede original + all downstream current accepted; write new versions
    to_replace = chain[start_idx:]
    new_rows: list[Checkpoint] = []
    for old, snap, step in zip(to_replace, snapshots, steps, strict=True):
        old.status = "superseded"
        ver = await max_version_for_click(db, play.id, old.click_number) + 1
        # After marking superseded, max still includes old version number
        is_target = old.id == original.id
        row = Checkpoint(
            play_id=play.id,
            user_id=play.user_id,
            click_number=old.click_number,
            version=ver,
            status="accepted",
            opening_balance=opening,
            settled_balance=snap.settled_balance,
            previous_balance=step.previous_balance,
            client_coin_in=client_c if is_target else old.client_coin_in,
            recorded_coin_in=await recorded_coin_in_through(db, play.id, old.click_number),
            coin_in_used=snap.coin_in,
            previous_coin_in=step.previous_coin_in,
            deposits=snap.deposits,
            withdrawals=snap.withdrawals,
            interval_deposits=snap.interval_deposits,
            interval_withdrawals=snap.interval_withdrawals,
            cumulative_recovery=step.recovery.r,
            interval_recovery=step.recovery.ri,
            interval_coin_in=step.recovery.ci,
            decision=step.decision.decision,
            poor_count_before=step.decision.poor_count_before,
            poor_count_after=step.decision.poor_count_after,
            client_request_id=client_request_id if is_target else None,
            supersedes_id=old.id,
            correction_reason=correction_reason if is_target else f"recalc_after_correction:{original.id}",
            corrected_by_user_id=correcting_user_id if is_target else None,
            accepted_at=utcnow(),
            cleared_at=utcnow(),
        )
        db.add(row)
        new_rows.append(row)

    await db.flush()

    # Effective chain = unchanged prefix + new_rows
    effective = list(chain[:start_idx]) + new_rows
    await _sync_play_after_chain(db, play, session, effective=effective)
    await _refresh_open_anchor(db, play)
    await db.flush()
    return new_rows[0]


async def submit_checkpoint(
    db: AsyncSession,
    play: Play,
    session: GameSession,
    *,
    checkpoint_id: uuid.UUID,
    client_coin_in: Decimal,
    settled_balance: Decimal,
    deposits: Decimal = Decimal("0"),
    withdrawals: Decimal = Decimal("0"),
    interval_deposits: Decimal = Decimal("0"),
    interval_withdrawals: Decimal = Decimal("0"),
    client_request_id: str | None = None,
    correction_reason: str | None = None,
    correcting_user_id: uuid.UUID | None = None,
    correction_of_checkpoint_id: uuid.UUID | None = None,
) -> Checkpoint:
    if correction_of_checkpoint_id is not None:
        if correcting_user_id is None or not correction_reason:
            raise DomainError(
                422,
                "correction_reason_required",
                "correction_of_checkpoint_id requires correction_reason",
            )
        return await correct_checkpoint(
            db,
            play,
            session,
            correction_of_checkpoint_id=correction_of_checkpoint_id,
            client_coin_in=client_coin_in,
            settled_balance=settled_balance,
            deposits=deposits,
            withdrawals=withdrawals,
            interval_deposits=interval_deposits,
            interval_withdrawals=interval_withdrawals,
            client_request_id=client_request_id,
            correction_reason=correction_reason,
            correcting_user_id=correcting_user_id,
        )

    open_cp = await get_open_checkpoint(db, play.id)
    if open_cp is None:
        raise DomainError(404, "checkpoint_not_found", "No open checkpoint for this play")
    if open_cp.id != checkpoint_id:
        raise DomainError(
            409,
            "checkpoint_id_mismatch",
            "checkpoint_id does not match the open checkpoint",
            extra={"checkpoint_id": str(open_cp.id)},
        )

    if client_request_id:
        prior = await db.scalar(
            select(Checkpoint).where(
                Checkpoint.play_id == play.id,
                Checkpoint.client_request_id == client_request_id,
                Checkpoint.status == "accepted",
            )
        )
        if prior is not None:
            if prior.client_coin_in is not None and money(prior.client_coin_in) != money(
                client_coin_in
            ):
                raise DomainError(
                    409,
                    "idempotency_conflict",
                    "idempotency_key was reused with a different body",
                )
            return prior

    client_c = money(client_coin_in)
    recorded = await recorded_coin_in_through(db, play.id, open_cp.click_number)
    open_cp.recorded_coin_in = recorded
    balance = money(settled_balance)
    open_cp.settled_balance = balance
    open_cp.client_coin_in = client_c
    open_cp.deposits = money(deposits)
    open_cp.withdrawals = money(withdrawals)
    open_cp.interval_deposits = money(interval_deposits)
    open_cp.interval_withdrawals = money(interval_withdrawals)
    if client_request_id:
        open_cp.client_request_id = client_request_id
    if correction_reason:
        open_cp.correction_reason = correction_reason
        open_cp.corrected_by_user_id = correcting_user_id

    if not within_coin_in_tolerance(client_c, recorded):
        open_cp.status = "needs_review"
        open_cp.decision = DECISION_NEEDS_REVIEW
        open_cp.review_reason = "coin_in_mismatch"
        open_cp.coin_in_used = None
        open_cp.cumulative_recovery = None
        open_cp.interval_recovery = None
        await db.flush()
        return open_cp

    c_used = recorded
    open_cp.coin_in_used = c_used
    open_cp.review_reason = None

    opening = money(
        play.opening_balance if play.opening_balance is not None else open_cp.opening_balance
    )
    recovery = compute_recovery(
        RecoveryInputs(
            b0=opening,
            b=balance,
            bp=money(open_cp.previous_balance),
            c=c_used,
            cp=money(open_cp.previous_coin_in),
            d=open_cp.deposits,
            w=open_cp.withdrawals,
            di=open_cp.interval_deposits,
            wi=open_cp.interval_withdrawals,
        )
    )
    decision = decide_checkpoint(
        r=recovery.r,
        ri=recovery.ri,
        poor_count_before=play.poor_count,
        needs_review=recovery.needs_review,
    )
    _apply_decision_fields(open_cp, recovery=recovery, decision=decision)

    if decision.decision == DECISION_NEEDS_REVIEW:
        await db.flush()
        return open_cp

    play.poor_count = decision.poor_count_after
    if decision.decision == DECISION_HARD_EXIT:
        from app.services import engine as engine_svc

        await engine_svc.hard_exit_play(db, play, session, reason="checkpoint_hard_exit")
    await db.flush()
    return open_cp
