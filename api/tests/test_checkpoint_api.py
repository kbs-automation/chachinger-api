"""API tests for checkpoint GET/POST and spin blocking."""

from decimal import Decimal
from uuid import UUID

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models import Checkpoint, Play, Spin
from tests.conftest import TestSession
from tests.helpers import API, begin_suggested_play, new_session, register


async def _seed_pending_at_click32(
    play_id: str, user_id: str, *, recorded: Decimal = Decimal("160.00")
) -> Checkpoint:
    async with TestSession() as db:
        play = await db.get(Play, UUID(play_id))
        assert play is not None
        play.total_clicks = 32
        play.opening_balance = Decimal("1000.00")
        play.poor_count = 0
        # Minimal spin rows so recorded_coin_in refresh stays consistent
        for i in range(1, 33):
            db.add(
                Spin(
                    play_id=play.id,
                    click_number=i,
                    posture="base",
                    bet_amount=Decimal("5.00"),
                    result_input="1x",
                )
            )
        recorded = Decimal("160.00")  # 32 * 5
        cp = Checkpoint(
            play_id=play.id,
            user_id=UUID(user_id),
            click_number=32,
            version=1,
            status="pending",
            opening_balance=Decimal("1000.00"),
            settled_balance=Decimal("948.00"),
            previous_balance=Decimal("1000.00"),
            recorded_coin_in=recorded,
            previous_coin_in=Decimal("0.00"),
        )
        db.add(cp)
        await db.commit()
        await db.refresh(cp)
        return cp


@pytest.mark.asyncio
async def test_get_none_then_pending_and_block_spin(client: AsyncClient) -> None:
    headers = await register(client)
    session = await new_session(client, headers)
    play = await begin_suggested_play(client, headers, session)
    play_id = play["play_id"]

    none_resp = await client.get(f"{API}/plays/{play_id}/checkpoint", headers=headers)
    assert none_resp.status_code == 200, none_resp.text
    assert none_resp.json()["status"] == "none"
    assert none_resp.json()["pending"] is False

    # Resolve user_id from play row
    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        user_id = str(row.user_id)

    cp = await _seed_pending_at_click32(play_id, user_id)

    get_resp = await client.get(f"{API}/plays/{play_id}/checkpoint", headers=headers)
    assert get_resp.status_code == 200, get_resp.text
    body = get_resp.json()
    assert body["pending"] is True
    assert body["status"] == "pending"
    assert body["click_number"] == 32
    assert body["spins_blocked"] is True
    assert body["checkpoint_id"] == str(cp.id)

    blocked = await client.post(f"{API}/plays/{play_id}/spins", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "checkpoint_required"


@pytest.mark.asyncio
async def test_submit_continue_clears_block(client: AsyncClient) -> None:
    headers = await register(client)
    session = await new_session(client, headers, budget=2000)
    play = await begin_suggested_play(client, headers, session)
    play_id = play["play_id"]

    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        user_id = str(row.user_id)

    cp = await _seed_pending_at_click32(play_id, user_id)

    # R = (948 - 1000 + 160) / 160 = 0.675 → CONTINUE
    resp = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp.id),
            "settled_balance": 948.0,
            "actual_coin_in_cumulative": 160.0,
            "idempotency_key": "cp-32-v1",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "committed"
    assert data["outcome"] == "continue"
    assert data["poor_count"] == 0
    assert data["spins_blocked"] is False
    assert data["route_extended"] is False
    assert data["guidance_only"] is False
    assert float(data["R"]) == pytest.approx(0.675, abs=1e-6)

    # Spins allowed again
    spin_resp = await client.post(f"{API}/plays/{play_id}/spins", headers=headers)
    assert spin_resp.status_code == 200, spin_resp.text


@pytest.mark.asyncio
async def test_submit_coin_in_mismatch_needs_review(client: AsyncClient) -> None:
    headers = await register(client)
    session = await new_session(client, headers)
    play = await begin_suggested_play(client, headers, session)
    play_id = play["play_id"]

    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        user_id = str(row.user_id)

    cp = await _seed_pending_at_click32(play_id, user_id)

    resp = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp.id),
            "settled_balance": 948.0,
            "actual_coin_in_cumulative": 175.0,
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["status"] == "needs_review"
    assert data["outcome"] == "needs_review"
    assert data["spins_blocked"] is True
    assert data["review_code"] == "coin_in_mismatch"

    blocked = await client.post(f"{API}/plays/{play_id}/spins", headers=headers)
    assert blocked.status_code == 409
    assert blocked.json()["detail"]["code"] == "checkpoint_needs_review"


@pytest.mark.asyncio
async def test_watch_then_hard_exit_on_second_poor(client: AsyncClient) -> None:
    headers = await register(client)
    session = await new_session(client, headers, budget=5000)
    play = await begin_suggested_play(client, headers, session)
    play_id = play["play_id"]

    async with TestSession() as db:
        row = await db.get(Play, UUID(play_id))
        assert row is not None
        user_id = str(row.user_id)
        # Seed spins 1-32 at $5
        for i in range(1, 33):
            db.add(
                Spin(
                    play_id=row.id,
                    click_number=i,
                    posture="base",
                    bet_amount=Decimal("5.00"),
                    result_input="1x",
                )
            )
        row.total_clicks = 32
        row.opening_balance = Decimal("1000.00")
        cp1 = Checkpoint(
            play_id=row.id,
            user_id=UUID(user_id),
            click_number=32,
            version=1,
            status="pending",
            opening_balance=Decimal("1000.00"),
            settled_balance=Decimal("800.00"),
            previous_balance=Decimal("1000.00"),
            recorded_coin_in=Decimal("160.00"),
            previous_coin_in=Decimal("0.00"),
        )
        db.add(cp1)
        await db.commit()
        await db.refresh(cp1)
        cp1_id = cp1.id

    # First poor → WATCH (R = (800-1000+160)/160 = 0.375)
    r1 = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp1_id),
            "settled_balance": 800.0,
            "actual_coin_in_cumulative": 160.0,
        },
    )
    assert r1.status_code == 200, r1.text
    assert r1.json()["outcome"] == "watch_continue"
    assert r1.json()["poor_count"] == 1
    assert r1.json()["guidance_only"] is True

    # Open second checkpoint at 48
    async with TestSession() as db:
        play_row = await db.get(Play, UUID(play_id))
        assert play_row is not None
        for i in range(33, 49):
            db.add(
                Spin(
                    play_id=play_row.id,
                    click_number=i,
                    posture="base",
                    bet_amount=Decimal("5.00"),
                    result_input="1x",
                )
            )
        play_row.total_clicks = 48
        cp2 = Checkpoint(
            play_id=play_row.id,
            user_id=play_row.user_id,
            click_number=48,
            version=1,
            status="pending",
            opening_balance=Decimal("1000.00"),
            settled_balance=Decimal("700.00"),
            previous_balance=Decimal("800.00"),
            recorded_coin_in=Decimal("240.00"),
            previous_coin_in=Decimal("160.00"),
        )
        db.add(cp2)
        await db.commit()
        await db.refresh(cp2)
        cp2_id = cp2.id

    # R poor and RI poor with poor_count 1 → HARD EXIT
    # R = (700-1000+240)/240 = -60/240 = -0.25
    # RI = (700-800+80)/80 = -20/80 = -0.25
    r2 = await client.post(
        f"{API}/plays/{play_id}/checkpoint",
        headers=headers,
        json={
            "checkpoint_id": str(cp2_id),
            "settled_balance": 700.0,
            "actual_coin_in_cumulative": 240.0,
        },
    )
    assert r2.status_code == 200, r2.text
    assert r2.json()["outcome"] == "hard_exit"
    assert r2.json()["poor_count"] == 2

    async with TestSession() as db:
        play_row = await db.scalar(select(Play).where(Play.id == UUID(play_id)))
        assert play_row is not None
        assert play_row.status == "hard_exit"
