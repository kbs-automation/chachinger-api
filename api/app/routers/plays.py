import uuid

from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.dependencies import get_current_user
from app.models import GameSession, Play, User
from app.schemas.plays import PlayStartResponse, PlayStateResponse, StartPlayRequest
from app.services import engine, play_tracker
from app.services import sessions as session_service
from app.services.errors import not_found

router = APIRouter(tags=["plays"])


async def load_owned_play(
    db: AsyncSession, user: User, play_id: uuid.UUID, for_update: bool = False
) -> tuple[Play, GameSession]:
    stmt = select(Play).where(Play.id == play_id, Play.user_id == user.id)
    if for_update:
        stmt = stmt.with_for_update()
    play = await db.scalar(stmt)
    if play is None:
        raise not_found("play")
    session_stmt = select(GameSession).where(GameSession.id == play.session_id)
    if for_update:
        session_stmt = session_stmt.with_for_update()
    session = await db.scalar(session_stmt)
    if session is None:
        raise not_found("session")
    return play, session


async def play_state(db: AsyncSession, play: Play, session: GameSession) -> PlayStateResponse:
    from app.services import checkpoint as checkpoint_svc

    posture, bet = await engine.upcoming_bet(db, play, session)
    cp_state = await checkpoint_svc.get_checkpoint_state(db, play)
    pending = cp_state if cp_state.get("pending") else None
    return PlayStateResponse(
        play_id=play.id,
        status=play.status,
        posture=posture,
        next_bet_amount=bet,
        play_progress_pct=engine.progress_pct(play.total_clicks, play.click_cap),
        play_number=play.play_number,
        cycle_number=play.cycle_number,
        click_cap=play.click_cap,
        result_type=play.result_type,
        win_amount=play.win_amount,
        current_balance=session.current_balance,
        pending_checkpoint=pending,
        poor_count=play.poor_count,
    )


@router.post(
    "/sessions/{session_id}/plays",
    response_model=PlayStartResponse,
    status_code=status.HTTP_201_CREATED,
)
async def start_play(
    session_id: uuid.UUID,
    body: StartPlayRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlayStartResponse:
    session = await session_service.get_owned_session(db, user, session_id, for_update=True)
    play = await play_tracker.start_play(
        db,
        session,
        body.confirmed_base,
        body.confirmed_press,
        body.confirmed_max,
        body.chosen_postures,
        body.confirmed_below_base,
    )
    posture, bet = await engine.upcoming_bet(db, play, session)
    await db.commit()
    return PlayStartResponse(
        play_id=play.id,
        status=play.status,
        posture=posture,
        next_bet_amount=bet,
        play_progress_pct=0,
        play_number=play.play_number,
        cycle_number=play.cycle_number,
        click_cap=play.click_cap,
        current_balance=session.current_balance,
        session_budget=session.session_budget,
        confirmed_below_base=play.confirmed_below_base,
    )


@router.get("/plays/{play_id}", response_model=PlayStateResponse)
async def get_play(
    play_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlayStateResponse:
    play, session = await load_owned_play(db, user, play_id)
    return await play_state(db, play, session)


@router.delete("/plays/{play_id}", status_code=status.HTTP_204_NO_CONTENT)
async def discard_play(
    play_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    play, session = await load_owned_play(db, user, play_id, for_update=True)
    await play_tracker.discard_unspun_play(db, play, session)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/plays/{play_id}/end", response_model=PlayStateResponse)
async def end_play(
    play_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PlayStateResponse:
    play, session = await load_owned_play(db, user, play_id, for_update=True)
    engine.end_play_manually(play, session)
    await db.commit()
    return await play_state(db, play, session)
