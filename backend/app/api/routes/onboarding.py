"""The applicant's onboarding run: submit the captures, then poll until it is decided.

`POST /onboarding/sessions` takes the applicant's own card front, card back and liveness
capture ids, opens a session and enqueues `onboarding.finish` on the checks worker; the page
polls `GET /onboarding/sessions/{case_id}`. After a `retake`, `POST .../{case_id}/card` sends
a new card front and back and runs the session again. The applicant sees only the status,
never a flag or a score (anti-probing). Applicant role; writes idempotent (D-039).
"""

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel
from sqlmodel import Session

from app.api.deps import ApplicantUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.jobs import finish_onboarding, jobs_app
from app.models import Capture, CaptureKind, OnboardingSession
from app.onboarding import RETAKE, SUBMITTED
from ekyc.agent.onboarding.messages import applicant_message

router = APIRouter(prefix="/onboarding/sessions", tags=["onboarding"])


class CardIn(BaseModel):
    card_front: str
    card_back: str


class SubmitIn(CardIn):
    liveness_capture: str


class SessionPublic(BaseModel):
    case_id: str
    status: str  # submitted | retake | approved | in_review
    message: str


def _public(s: OnboardingSession) -> SessionPublic:
    return SessionPublic(
        case_id=s.case_id,
        status=s.status,
        message=applicant_message(s.status, retake_hint=s.retake_hint),
    )


def _own_capture(
    session: Session, owner_id: uuid.UUID, capture_id: str, kind: CaptureKind
) -> str:
    c = session.get(Capture, capture_id)
    if c is None or c.owner_id != owner_id or c.kind != kind:
        raise HTTPException(
            status_code=422,
            detail={"code": "CAPTURE_NOT_YOURS", "capture_id": capture_id},
        )
    return capture_id


def _own_session(
    session: Session, owner_id: uuid.UUID, case_id: str
) -> OnboardingSession:
    s = session.get(OnboardingSession, case_id)
    if s is None or s.owner_id != owner_id:  # another applicant's case is not found
        raise HTTPException(status_code=404, detail={"code": "SESSION_NOT_FOUND"})
    return s


def _enqueue(case_id: str) -> None:
    with jobs_app.open():
        finish_onboarding.configure(lock=case_id, queueing_lock=case_id).defer(
            case_id=case_id
        )


@router.post("", response_model=SessionPublic)
def submit(
    body: SubmitIn, session: SessionDep, applicant: ApplicantUser, key: IdempotencyKey
) -> Any:
    def work() -> SessionPublic:
        s = OnboardingSession(
            case_id=f"case-{uuid.uuid4().hex[:16]}",
            owner_id=applicant.id,
            status=SUBMITTED,
            front_capture_id=_own_capture(
                session, applicant.id, body.card_front, CaptureKind.card_front
            ),
            back_capture_id=_own_capture(
                session, applicant.id, body.card_back, CaptureKind.card_back
            ),
            liveness_capture_id=_own_capture(
                session, applicant.id, body.liveness_capture, CaptureKind.liveness
            ),
        )
        session.add(s)
        session.flush()
        _enqueue(s.case_id)
        return _public(s)

    return once(
        session,
        owner_id=applicant.id,
        scope="onboarding.submit",
        key=key,
        request=request_hash(body.card_front, body.card_back, body.liveness_capture),
        work=work,
    )


@router.post("/{case_id}/card", response_model=SessionPublic)
def retake_card(
    case_id: str,
    body: CardIn,
    session: SessionDep,
    applicant: ApplicantUser,
    key: IdempotencyKey,
) -> Any:
    """409 NOT_RETAKE unless the session asked for a new card."""

    def work() -> SessionPublic:
        s = _own_session(session, applicant.id, case_id)
        if s.status != RETAKE:
            raise HTTPException(status_code=409, detail={"code": "NOT_RETAKE"})
        s.front_capture_id = _own_capture(
            session, applicant.id, body.card_front, CaptureKind.card_front
        )
        s.back_capture_id = _own_capture(
            session, applicant.id, body.card_back, CaptureKind.card_back
        )
        s.status = SUBMITTED
        s.retake_hint = None
        session.add(s)
        session.flush()
        _enqueue(case_id)
        return _public(s)

    return once(
        session,
        owner_id=applicant.id,
        scope="onboarding.retake",
        key=key,
        request=request_hash(case_id, body.card_front, body.card_back),
        work=work,
    )


@router.get("/{case_id}", response_model=SessionPublic)
def read_session(case_id: str, session: SessionDep, applicant: ApplicantUser) -> Any:
    return _public(_own_session(session, applicant.id, case_id))
