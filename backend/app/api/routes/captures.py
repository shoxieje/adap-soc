"""Captures from the onboarding wizard: the card sides (D-033) and the liveness clip (D-035).

A rejected upload answers 422 with `{"code": ...}` (a `CaptureRejected` code); the wizard maps
the code to a fixed message and asks for a retake. Nothing rejected reaches a check.

Every route here changes state, so each takes an Idempotency-Key and runs through `once()`
(D-039): a retry after a lost answer gets the first answer back and does nothing twice.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from sqlmodel import col, func, select, update

from app.api.deps import ApplicantUser, SessionDep
from app.api.idempotency import IdempotencyKey, once, request_hash
from app.core.config import settings
from app.live_review import notify_case
from app.models import (
    Capture,
    CaptureKind,
    CapturePublic,
    ChallengeStepPublic,
    LivenessSession,
    LivenessSessionPublic,
    User,
)
from ekyc.capture.card import ingest_card
from ekyc.capture.images import MAX_IMAGE_BYTES
from ekyc.capture.liveness import MAX_CLIP_BYTES, draw_challenge, ingest_clip
from ekyc.capture.rejection import CaptureRejected
from ekyc.contracts.capture import CardSide
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.store import ImageStore, store_root

router = APIRouter(prefix="/captures", tags=["captures"])


def get_store() -> ImageStore:
    return ImageStore(store_root(settings.IMAGE_STORE_DIR), settings.IMAGE_STORE_KEY)


StoreDep = Annotated[ImageStore, Depends(get_store)]


def _rejected(code: str, status_code: int = 422) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code})


@router.post("/card/{side}", response_model=CapturePublic)
def upload_card(
    side: CardSide,
    image: UploadFile,
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """One side of the card: the full camera frame, uncropped (JPEG or PNG)."""
    data = image.file.read(MAX_IMAGE_BYTES + 1)

    def work() -> CapturePublic:
        try:
            card = ingest_card(store, data, side)
        except CaptureRejected as e:
            raise _rejected(e.code)
        kind = CaptureKind.card_front if side == "front" else CaptureKind.card_back
        session.add(Capture(id=card.capture_id, owner_id=applicant.id, kind=kind))
        session.flush()
        notify_case(session, f"draft-{applicant.id}")
        return CapturePublic(capture_id=card.capture_id, kind=kind)

    return once(
        session,
        owner_id=applicant.id,
        scope="capture.card",
        key=key,
        request=request_hash(side, data),
        work=work,
    )


@router.post("/liveness/sessions", response_model=LivenessSessionPublic)
def open_liveness_session(
    session: SessionDep, applicant: ApplicantUser, key: IdempotencyKey
) -> Any:
    """A new challenge and its nonce. Opened when the applicant is framed, not at page load,
    so the nonce lifetime covers only the recording and the upload."""
    return once(
        session,
        owner_id=applicant.id,
        scope="capture.liveness_session",
        key=key,
        request=request_hash(),
        work=lambda: _open_session(session, applicant.id),
    )


def _open_session(session: SessionDep, owner_id: uuid.UUID) -> LivenessSessionPublic:
    cfg = load_thresholds().liveness_clip
    # One open at a time per applicant: without the lock, parallel opens all read the same
    # count and each insert a session, past the limit the anti-replay bound rests on.
    # NO KEY UPDATE: it serializes the opens but not the foreign-key share lock the
    # idempotency claim already holds on this row (FOR UPDATE would deadlock two opens).
    session.exec(
        select(User.id).where(User.id == owner_id).with_for_update(key_share=True)
    )
    since = datetime.now(UTC) - timedelta(hours=24)
    opened = session.exec(
        select(func.count())
        .select_from(LivenessSession)
        .where(
            LivenessSession.owner_id == owner_id,
            col(LivenessSession.created_at) >= since,
        )
    ).one()
    if opened >= cfg.max_sessions_24h:
        raise _rejected("LIVENESS_SESSION_LIMIT", 429)
    steps = draw_challenge(cfg)
    row = LivenessSession(
        owner_id=owner_id,
        challenge=[{"action": s.action, "gap_ms": s.gap_ms} for s in steps],
        cap_ms=round(cfg.cap_s * 1000),
    )
    session.add(row)
    session.flush()
    return LivenessSessionPublic(
        nonce=row.id,
        challenge=[
            ChallengeStepPublic(action=s.action, gap_ms=s.gap_ms) for s in steps
        ],
        cap_ms=row.cap_ms,
    )


@router.post("/liveness/sessions/{nonce}", response_model=CapturePublic)
def upload_liveness(
    nonce: uuid.UUID,
    clip: UploadFile,
    still: UploadFile,
    session: SessionDep,
    applicant: ApplicantUser,
    store: StoreDep,
    key: IdempotencyKey,
) -> Any:
    """The recorded challenge and the "look straight" still, bound to the nonce. The nonce is
    consumed by this call, accepted or not."""
    clip_data = clip.file.read(MAX_CLIP_BYTES + 1)
    still_data = still.file.read(MAX_IMAGE_BYTES + 1)
    return once(
        session,
        owner_id=applicant.id,
        scope="capture.liveness_clip",
        key=key,
        request=request_hash(str(nonce), clip_data, still_data),
        work=lambda: _ingest_liveness(
            session, store, nonce, applicant.id, clip_data, still_data
        ),
    )


def _ingest_liveness(
    session: SessionDep,
    store: ImageStore,
    nonce: uuid.UUID,
    owner_id: uuid.UUID,
    clip: bytes,
    still: bytes,
) -> CapturePublic:
    cfg = load_thresholds().liveness_clip
    now = datetime.now(UTC)
    consumed = session.exec(
        update(LivenessSession)
        .where(
            col(LivenessSession.id) == nonce,
            col(LivenessSession.owner_id) == owner_id,
            col(LivenessSession.consumed_at).is_(None),
        )
        .values(consumed_at=now)
        .returning(col(LivenessSession.challenge), col(LivenessSession.created_at))
    ).first()
    if consumed is None:
        raise _rejected("LIVENESS_SESSION_INVALID", 404)
    challenge, created_at = consumed

    def reject(code: str) -> HTTPException:
        row = session.get(LivenessSession, nonce)
        if row is not None:
            row.rejection = code
            session.flush()
        return _rejected(code)

    if now > created_at + timedelta(seconds=cfg.cap_s + cfg.upload_grace_s):
        raise reject("LIVENESS_SESSION_EXPIRED")
    try:
        capture = ingest_clip(
            store,
            clip,
            still,
            nonce=str(nonce),
            challenge=[step["action"] for step in challenge],
            cfg=cfg,
        )
    except CaptureRejected as e:
        raise reject(e.code)

    row = session.get(LivenessSession, nonce)
    if row is not None:
        row.capture_id = capture.capture_id
    session.add(
        Capture(id=capture.capture_id, owner_id=owner_id, kind=CaptureKind.liveness)
    )
    session.flush()
    notify_case(session, f"draft-{owner_id}")
    return CapturePublic(capture_id=capture.capture_id, kind=CaptureKind.liveness)
