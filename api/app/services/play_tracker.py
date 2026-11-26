"""play_number / cycle_number management and play creation."""

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.engine import mode_engine, postures, routes, zone_maps
from app.models import GameSession, Play
from app.services import budget
from app.services.errors import DomainError, not_found


async def active_play(db: AsyncSession, session_id) -> Play | None:
    return await db.scalar(
        select(Play).where(Play.session_id == session_id, Play.status == "active")
    )


async def latest_play(db: AsyncSession, session_id) -> Play | None:
    return await db.scalar(
        select(Play)
        .where(Play.session_id == session_id)
        .order_by(Play.cycle_number.desc(), Play.play_number.desc())
        .limit(1)
    )


def next_position(last: Play | None) -> tuple[int, int]:
    if last is None:
        return 1, 1
    play_number, cycle_number = last.play_number + 1, last.cycle_number
    if play_number > zone_maps.PLAYS_PER_CYCLE:
        return 1, cycle_number + 1
    return play_number, cycle_number


async def discard_unspun_play(db: AsyncSession, play: Play, session: GameSession) -> None:
    """Backing out of the engine before the first spin returns the player to bet setup."""
    if session.status != "active" or play.status != "active":
        raise DomainError(409, "play_not_active", "Play is not active")
    if play.total_clicks:
        raise DomainError(409, "play_has_spins", "A play with spins cannot be discarded")
    if play.route:
        session.pending_route = play.route
    await db.delete(play)
    session.play_count = max((session.play_count or 0) - 1, 0)


async def start_play(
    db: AsyncSession,
    session: GameSession,
    base: Decimal,
    press: Decimal,
    max_bet: Decimal,
    active: tuple[str, ...] = postures.DEFAULT_ACTIVE,
    below_base: Decimal | None = None,
) -> Play:
    if session.status != "active":
        raise DomainError(409, "session_not_active", "Session is not active")
    if await active_play(db, session.id) is not None:
        raise DomainError(409, "play_already_active", "Finish the current play first")

    last = await latest_play(db, session.id)
    play_number, cycle_number = next_position(last)

    if last is None:
        config = await mode_engine.get_mode_config(db, session.p1_mode)
        if config is None:
            raise not_found("mode")
        required = budget.p1_budget_target(
            config,
            session.player_budget or session.session_budget,
            base,
            press,
            max_bet,
            active,
            below_base,
        )
        if required > session.session_budget:
            raise DomainError(
                409,
                "budget_recalculation_required",
                "Bets need a larger Session Budget; call /recalculate-budget first",
                {"required_budget": float(required)},
            )
        p1_mode: str | None = session.p1_mode
        p1_mode_active = session.p1_mode != "entertainment"
        click_cap = config.click_cap
        chosen_route = None
    else:
        from app.services import next_route as next_route_service

        click_cap = next_route_service.require_fresh_quote_for_play(session)
        chosen_route: str | None = session.pending_route
        p1_mode, p1_mode_active = None, False
        session.pending_route = None
        session.pending_quote = None

    play = Play(
        session_id=session.id,
        user_id=session.user_id,
        play_number=play_number,
        cycle_number=cycle_number,
        p1_mode=p1_mode,
        p1_mode_active=p1_mode_active,
        route=chosen_route,
        total_clicks=0,
        click_cap=click_cap,
        confirmed_base=base,
        confirmed_press=press,
        confirmed_max=max_bet,
        confirmed_below_base=below_base,
        opening_balance=session.current_balance,
        poor_count=0,
        active_postures=postures.to_column(active),
        status="active",
    )
    db.add(play)
    session.play_count = (session.play_count or 0) + 1
    session.cycle_number = cycle_number
    session.confirmed_base = base
    session.confirmed_press = press
    session.confirmed_max = max_bet
    session.confirmed_below_base = below_base
    await db.flush()
    return play
