"""Versioned corrections: preserve originals, recalc downstream, no double-count."""

from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.engine.checkpoint import CheckpointSnapshot, recalculate_chain
from app.models import Checkpoint, Play, Spin
from tests.conftest import TestSession
from tests.helpers import API, begin_suggested_play, new_session, register


def test_recalculate_chain_no_double_count() -> None:
    # First poor → watch (poor=1); second poor+RI fail → hard exit (poor=2)
    steps = recalculate_chain(
        opening_balance=Decimal("1000"),
        snapshots=[
            CheckpointSnapshot(
                click_number=32,
                settled_balance=Decimal("800"),
                coin_in=Decimal("160"),
            ),
            CheckpointSnapshot(
                click_number=48,
                settled_balance=Decimal("700"),
                coin_in=Decimal("240"),
            ),
        ],
    )
    assert steps[0].decision.decision == "WATCH_CONTINUE"
    assert steps[0].decision.poor_count_after == 1
    assert steps[1].decision.decision == "HARD_EXIT"
    assert steps[1].decision.poor_count_after == 2

    # Correct first to pass → poor resets; second becomes first poor → watch only
    revised = recalculate_chain(
        opening_balance=Decimal("1000"),
        snapshots=[
            CheckpointSnapshot(
                click_number=32,
                settled_balance=Decimal("948"),
                coin_in=Decimal("160"),
            ),
            CheckpointSnapshot(
                click_number=48,
                settled_balance=Decimal("700"),
                coin_in=Decimal("240"),
            ),
        ],
    )
    assert revised[0].decision.decision == "CONTINUE"
    assert revised[0].decision.poor_count_after == 0
    assert revised[1].decision.decision == "WATCH_CONTINUE"
    assert revised[1].decision.poor_count_after == 1


async def _seed_spins(db, play_id: UUID, through: int, bet: Decimal = Decimal("5.00")) -> None:
    existing = {
        c
        for c in (
            await db.scalars(select(Spin.click_number).where(Spin.play_id == play_id))
        ).all()
    }
    for i in range(1, through + 1):
        if i in existing:
            continue
        db.add(
            Spin(
                play_id=play_id,
                click_number=i,
                posture="base",
                bet_amount=bet,
                result_input="1x",
            )
        )


@pytest.mark.asyncio
async def test_versioned_correction_recalculates_downstream(client: AsyncClient) -> None:
    headers = await register(client)
    session = await new_session(client, headers, budget=5000)
    play = await begin_suggested_play(client, headers, session)
    play_id = play["play_id"]

    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        await _seed_spins(db, row.id, 48)
        row.total_clicks = 48
        row.opening_balance = Decimal("1000.00")
        row.poor_count = 0
        cp32 = Checkpoint(
            play_id=row.id,
            user_id=row.user_id,
            click_number=32,
            version=1,
            status="pending",
            opening_balance=Decimal("1000.00"),
            settled_balance=Decimal("800.00"),
            previous_balance=Decimal("1000.00"),
            recorded_coin_in=Decimal("160.00"),
            previous_coin_in=Decimal("0.00"),
        )
        db.add(cp32)
        await db.commit()
        await db.refresh(cp32)
        cp32_id = cp32.id

    # Commit first poor
    r1 = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp32_id),
            "settled_balance": 800.0,
            "actual_coin_in_cumulative": 160.0,
            "idempotency_key": "cp32-v1",
        },
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["outcome"] == "watch_continue"
    assert r1.json()["poor_count"] == 1

    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        cp48 = Checkpoint(
            play_id=row.id,
            user_id=row.user_id,
            click_number=48,
            version=1,
            status="pending",
            opening_balance=Decimal("1000.00"),
            settled_balance=Decimal("700.00"),
            previous_balance=Decimal("800.00"),
            recorded_coin_in=Decimal("240.00"),
            previous_coin_in=Decimal("160.00"),
        )
        db.add(cp48)
        await db.commit()
        await db.refresh(cp48)
        cp48_id = cp48.id

    r2 = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp48_id),
            "settled_balance": 700.0,
            "actual_coin_in_cumulative": 240.0,
            "idempotency_key": "cp48-v1",
        },
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["outcome"] == "hard_exit"
    assert r2.json()["poor_count"] == 2

    # Correct CP32 to a passing recovery — new key + correction_of
    corr = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp32_id),
            "correction_of_checkpoint_id": str(cp32_id),
            "settled_balance": 948.0,
            "actual_coin_in_cumulative": 160.0,
            "idempotency_key": "cp32-v2-correction",
            "correction_reason": "player restated settled balance",
        },
    )
    assert corr.status_code == 200, corr.text
    body = corr.json()
    assert body["outcome"] == "continue"
    assert body["version"] == 2
    assert body["supersedes_id"] == str(cp32_id)
    assert body["poor_count"] == 1  # downstream watch only — not 2 or 3
    assert body["correction_reason"] == "player restated settled balance"

    async with TestSession() as db:
        originals = (
            await db.scalars(
                select(Checkpoint).where(
                    Checkpoint.play_id == UUID(play_id),
                    Checkpoint.status == "superseded",
                )
            )
        ).all()
        assert len(originals) == 2  # 32 and 48 superseded
        assert {c.click_number for c in originals} == {32, 48}

        accepted = (
            await db.scalars(
                select(Checkpoint).where(
                    Checkpoint.play_id == UUID(play_id),
                    Checkpoint.status == "accepted",
                )
            )
        ).all()
        assert len(accepted) == 2
        by_click = {c.click_number: c for c in accepted}
        assert by_click[32].decision == "CONTINUE"
        assert by_click[32].version == 2
        assert by_click[48].decision == "WATCH_CONTINUE"
        assert by_click[48].version == 2
        assert by_click[48].poor_count_after == 1

        play_row = await db.get(Play, UUID(play_id))
        assert play_row is not None
        assert play_row.poor_count == 1
        # Hard Exit remains terminal until client approves item 21 (no restore to active).
        assert play_row.status == "hard_exit"

    # Idempotent replay of same correction key
    replay = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp32_id),
            "correction_of_checkpoint_id": str(cp32_id),
            "settled_balance": 948.0,
            "actual_coin_in_cumulative": 160.0,
            "idempotency_key": "cp32-v2-correction",
            "correction_reason": "player restated settled balance",
        },
    )
    assert replay.status_code == 200, replay.text
    assert replay.json()["checkpoint_id"] == body["checkpoint_id"]
