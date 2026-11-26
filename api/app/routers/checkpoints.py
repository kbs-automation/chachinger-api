import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.dependencies import get_current_user, user_rate_limit
from app.models import User
from app.routers.plays import load_owned_play
from app.schemas.checkpoint import (
    CheckpointGetResponse,
    CheckpointSubmitRequest,
    CheckpointSubmitResponse,
)
from app.services import checkpoint as checkpoint_svc

router = APIRouter(prefix="/plays/{play_id}/checkpoint", tags=["checkpoints"])


@router.get("", response_model=CheckpointGetResponse)
async def get_checkpoint(
    play_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CheckpointGetResponse:
    play, _session = await load_owned_play(db, user, play_id)
    payload = await checkpoint_svc.get_checkpoint_state(db, play)
    return CheckpointGetResponse.model_validate(payload)


@router.post(
    "",
    response_model=CheckpointSubmitResponse,
    dependencies=[Depends(user_rate_limit("checkpoints", 60, 60))],
)
async def submit_checkpoint(
    play_id: uuid.UUID,
    body: CheckpointSubmitRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CheckpointSubmitResponse:
    play, session = await load_owned_play(db, user, play_id, for_update=True)
    correcting = body.correction_of_checkpoint_id is not None or bool(body.correction_reason)
    cp = await checkpoint_svc.submit_checkpoint(
        db,
        play,
        session,
        checkpoint_id=body.checkpoint_id,
        client_coin_in=body.actual_coin_in_cumulative,
        settled_balance=body.settled_balance,
        deposits=body.deposits,
        withdrawals=body.withdrawals,
        interval_deposits=body.interval_deposits,
        interval_withdrawals=body.interval_withdrawals,
        client_request_id=body.idempotency_key,
        correction_reason=body.correction_reason,
        correcting_user_id=user.id if correcting else None,
        correction_of_checkpoint_id=body.correction_of_checkpoint_id,
    )
    await db.commit()
    await db.refresh(play)
    await db.refresh(cp)
    return CheckpointSubmitResponse.model_validate(
        checkpoint_svc.build_submit_response(play, cp)
    )
