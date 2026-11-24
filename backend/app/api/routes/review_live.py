"""Live review: read current onboarding state, mint a short stream token, and push SSE signals."""

import asyncio
import json
import uuid
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlmodel import Session, col, select

from app.api.deps import ReviewerUser, SessionDep
from app.core.config import settings
from app.core.db import engine
from app.live_review import (
    LIVE_TOKEN_TTL_S,
    PING_INTERVAL_S,
    LiveStep,
    check_duration_ms,
    live_hub,
    mint_live_token,
    session_step,
    verify_live_token,
)
from app.models import CheckRun, OnboardingSession, Role, User, get_datetime_utc
from app.stores.cases import SqlDecisionStore
from ekyc.policy.thresholds import load_thresholds

router = APIRouter(prefix="/review/live", tags=["review"])
IN_PROGRESS_STATUSES = ("in_progress", "submitted", "retake")
RECENT_WINDOW = timedelta(minutes=30)


class LiveCheck(BaseModel):
    check: str
    state: Literal["waiting", "done"]
    status: str | None = None
    score: float | None = None
    threshold: float | None = None
    direction: str | None = None
    duration_ms: int | None = None


class LiveSession(BaseModel):
    case_id: str
    applicant: str
    step: LiveStep
    status: str
    started_at: datetime
    updated_at: datetime
    outcome: str | None = None
    checks: list[LiveCheck]


class LiveTokenPublic(BaseModel):
    token: str
    expires_in: int


def _check_stream_user(sub: str) -> None:
    try:
        uid = uuid.UUID(sub)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid stream token")
    with Session(engine) as session:
        user = session.get(User, uid)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid stream token")
    if user.role is not Role.reviewer:
        raise HTTPException(status_code=403, detail="Reviewers only")


@router.get("", response_model=list[LiveSession])
def read_live_review(session: SessionDep, _: ReviewerUser) -> Any:
    cutoff = get_datetime_utc() - RECENT_WINDOW
    rows = session.exec(
        select(OnboardingSession, User.full_name)
        .join(User, col(User.id) == col(OnboardingSession.owner_id))
        .where(
            col(OnboardingSession.status).in_(IN_PROGRESS_STATUSES)
            | (col(OnboardingSession.updated_at) >= cutoff)
        )
        .order_by(
            col(OnboardingSession.updated_at).desc(),
            col(OnboardingSession.case_id).desc(),
        )
    ).all()
    if not rows:
        return []
    case_ids = [s.case_id for s, _ in rows]
    runs = session.exec(
        select(CheckRun)
        .where(col(CheckRun.case_id).in_(case_ids))
        .distinct(col(CheckRun.case_id), col(CheckRun.check_name))
        .order_by(
            col(CheckRun.case_id),
            col(CheckRun.check_name),
            col(CheckRun.created_at).desc(),
            col(CheckRun.id).desc(),
        )
    ).all()
    latest = {(r.case_id, r.check_name): r for r in runs}
    decisions = SqlDecisionStore(session).latest_for_cases(case_ids)
    th = load_thresholds()
    return [
        LiveSession(
            case_id=s.case_id,
            applicant=full_name or "",
            step=session_step(s),
            status=s.status,
            started_at=s.created_at,
            updated_at=s.updated_at,
            outcome=decisions[s.case_id].outcome if s.case_id in decisions else None,
            checks=[
                LiveCheck(
                    check=name,
                    state="done",
                    status=r.status,
                    score=r.score,
                    threshold=r.threshold,
                    direction=r.direction,
                    duration_ms=check_duration_ms(r),
                )
                if (r := latest.get((s.case_id, name))) is not None
                else LiveCheck(
                    check=name,
                    state="waiting",
                    threshold=th.checks[name].threshold,
                    direction=th.checks[name].direction,
                )
                for name in th.required_checks
            ],
        )
        for s, full_name in rows
    ]


@router.post("/token", response_model=LiveTokenPublic)
def create_live_token(reviewer: ReviewerUser) -> LiveTokenPublic:
    return LiveTokenPublic(
        token=mint_live_token(str(reviewer.id), secret=settings.SECRET_KEY),
        expires_in=LIVE_TOKEN_TTL_S,
    )


@router.get("/stream")
async def stream_live_review(
    token: str | None = Query(default=None),
) -> StreamingResponse:
    if not token:
        raise HTTPException(status_code=401, detail="Missing stream token")
    try:
        sub = verify_live_token(token, secret=settings.SECRET_KEY)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid or expired stream token")
    await asyncio.to_thread(_check_stream_user, sub)

    async def events() -> AsyncIterator[str]:
        with live_hub.subscribe() as queue:
            await live_hub.wait_ready(timeout=2.0)
            yield "retry: 3000\n\n"
            while True:
                try:
                    case_id = await asyncio.wait_for(
                        queue.get(), timeout=PING_INTERVAL_S
                    )
                except TimeoutError:
                    yield ": ping\n\n"
                    continue
                yield f"event: changed\ndata: {json.dumps({'case_id': case_id})}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
