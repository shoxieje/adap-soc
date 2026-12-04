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
from app.models import (
    Capture,
    CaptureKind,
    CheckRun,
    OnboardingSession,
    Role,
    Trace,
    User,
    get_datetime_utc,
)
from app.onboarding import RETAKE
from app.stores.cases import SqlDecisionStore
from ekyc.policy.thresholds import load_thresholds

router = APIRouter(prefix="/review/live", tags=["review"])
IN_PROGRESS_STATUSES = (
    "in_progress",
    "submitted",
    "retake",
    "unsupported",
    "uncertain",
)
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
    trace_id: str | None = None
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


def _draft_step(kinds: set[CaptureKind]) -> LiveStep:
    if CaptureKind.liveness in kinds:
        return "checking"
    if CaptureKind.card_back in kinds:
        return "face"
    if CaptureKind.card_front in kinds:
        return "card_back"
    return "card_front"


def draft_captures(
    captures: list[Capture],
    *,
    attached: set[str],
    latest_session: dict[uuid.UUID, OnboardingSession],
) -> dict[uuid.UUID, list[Capture]]:
    """Captures of an onboarding not yet submitted, by owner. A capture no session holds is a
    draft only if it is newer than the owner's latest session: an older one was replaced (a
    retake, a second upload before submit). While that session asks for a retake, its own row
    shows the applicant's progress, so it has no draft."""
    out: dict[uuid.UUID, list[Capture]] = {}
    for cap in captures:
        if cap.id in attached:
            continue
        last = latest_session.get(cap.owner_id)
        if last is not None and (
            last.status == RETAKE or cap.created_at <= last.updated_at
        ):
            continue
        out.setdefault(cap.owner_id, []).append(cap)
    return out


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
    attached_captures: set[str] = set()
    for s, _name in rows:
        for cid in (s.front_capture_id, s.back_capture_id, s.liveness_capture_id):
            if cid is not None:
                attached_captures.add(cid)

    recent_captures = session.exec(
        select(Capture, User.full_name)
        .join(User, col(User.id) == col(Capture.owner_id))
        .where(col(Capture.created_at) >= cutoff)
        .order_by(col(Capture.created_at).desc())
    ).all()
    names = {cap.owner_id: full_name or "" for cap, full_name in recent_captures}
    latest_session = {
        s.owner_id: s
        for s in session.exec(
            select(OnboardingSession)
            .where(col(OnboardingSession.owner_id).in_(names))
            .distinct(col(OnboardingSession.owner_id))
            .order_by(
                col(OnboardingSession.owner_id),
                col(OnboardingSession.updated_at).desc(),
            )
        ).all()
    }
    drafts_by_owner = {
        owner_id: (names[owner_id], caps)
        for owner_id, caps in draft_captures(
            [cap for cap, _name in recent_captures],
            attached=attached_captures,
            latest_session=latest_session,
        ).items()
    }

    th = load_thresholds()
    waiting_checks = [
        LiveCheck(
            check=name,
            state="waiting",
            threshold=th.checks[name].threshold,
            direction=th.checks[name].direction,
        )
        for name in th.required_checks
    ]
    draft_sessions = [
        LiveSession(
            case_id=f"draft-{owner_id}",
            applicant=full_name,
            step=_draft_step({c.kind for c in caps}),
            status="in_progress",
            started_at=min(c.created_at for c in caps),
            updated_at=max(c.created_at for c in caps),
            outcome=None,
            trace_id=None,
            checks=list(waiting_checks),
        )
        for owner_id, (full_name, caps) in drafts_by_owner.items()
    ]

    if not rows:
        return sorted(draft_sessions, key=lambda item: item.updated_at, reverse=True)

    case_ids = [s.case_id for s, _name in rows]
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
    trace_rows = session.exec(
        select(Trace.subject_id, Trace.trace_id)
        .where(
            Trace.name == "onboarding.run",
            col(Trace.subject_id).in_(case_ids),
        )
        .order_by(col(Trace.started_at).desc(), col(Trace.trace_id).desc())
    ).all()
    traces_by_case: dict[str, str] = {}
    for subj, tid in trace_rows:
        if subj is not None and subj not in traces_by_case:
            traces_by_case[subj] = tid
    decisions = SqlDecisionStore(session).latest_for_cases(case_ids)
    submitted_sessions = [
        LiveSession(
            case_id=s.case_id,
            applicant=full_name or "",
            step=session_step(s),
            status=s.status,
            started_at=s.created_at,
            updated_at=s.updated_at,
            outcome=decisions[s.case_id].outcome if s.case_id in decisions else None,
            trace_id=traces_by_case.get(s.case_id),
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
    return sorted(
        draft_sessions + submitted_sessions,
        key=lambda item: (item.updated_at, item.case_id),
        reverse=True,
    )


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
