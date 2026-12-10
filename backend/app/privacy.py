"""PDPA retention and delete-on-request erasure for onboarding identity data.

Verified sessions (policy GREEN or reviewer approve) are on 5-year AML legal hold
(Law 14/2022/QH15) and are never erased. `erase_onboarding` clears sensitive rows and
detached audit payloads in one transaction, appends one `privacy.erased` event, and
deletes encrypted image-store blobs after commit.
"""

import json
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import delete, func, or_
from sqlmodel import Session, col, select

from app.core.config import settings
from app.models import (
    AuditEventRow,
    AuditPayloadRow,
    BankAccount,
    Capture,
    CardField,
    CheckRun,
    DecisionRow,
    FaceEmbedding,
    OnboardingSession,
    User,
)
from app.onboarding import APPROVED, IN_REVIEW, RETAKE, SUBMITTED
from app.stores.audit import SqlAuditLog
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.liveness import LivenessCapture
from ekyc.storage.store import ImageStore, StoreError, store_root

EraseReason = Literal["retention", "request"]
PRIVACY_ERASED = "privacy.erased"
ACCOUNT_DELETED = "privacy.account_deleted"


class LegalHoldError(Exception):
    """Raised when a 5-year AML retention hold blocks erasure or deletion."""


class SessionInProgressError(Exception):
    """Raised when a submitted onboarding session is still owned by a checks worker."""


def _default_store() -> ImageStore:
    return ImageStore(store_root(settings.IMAGE_STORE_DIR), settings.IMAGE_STORE_KEY)


def capture_blob_refs(store: ImageStore, capture_id: str) -> list[str]:
    """Return image refs before `cap-<id>` so a crash mid-delete can still retry."""
    cap_ref = f"cap-{capture_id}"
    try:
        raw = store.get(cap_ref)
    except StoreError:
        return []
    data = json.loads(raw)
    if "frames" in data:
        live = LivenessCapture.model_validate(data)
        return [*(f.image for f in live.frames), live.still, cap_ref]
    return [CardCapture.model_validate(data).image, cap_ref]


def delete_blobs(store: ImageStore, refs: Iterable[str]) -> None:
    """Idempotently delete store blobs (missing or invalid refs are ignored)."""
    for ref in dict.fromkeys(refs):
        try:
            store.delete(ref)
        except StoreError:
            pass


def is_past_retention(
    *,
    now: datetime,
    status: str,
    updated_at: datetime,
    latest_decision: tuple[str, str, datetime] | None,
) -> bool:
    """True when a session is past its retention window and not verified."""
    if status == APPROVED or (
        latest_decision is not None and latest_decision[1] == "GREEN"
    ):
        return False
    if status in ("in_progress", RETAKE):
        return updated_at < now - timedelta(days=settings.RETENTION_ABANDONED_DAYS)
    if latest_decision is not None:
        decided_by, outcome, decided_at = latest_decision
        if decided_by == "reviewer" and outcome == "AMBER":
            return decided_at < now - timedelta(days=settings.RETENTION_ABANDONED_DAYS)
        if outcome == "RED" and (decided_by == "reviewer" or status == "rejected"):
            return decided_at < now - timedelta(days=settings.RETENTION_REJECTED_DAYS)
    return False


def has_verified_session(session: Session, owner_id: uuid.UUID) -> bool:
    """True if the applicant has any verified onboarding session (5-year AML hold)."""
    rows = session.exec(
        select(OnboardingSession.case_id, OnboardingSession.status).where(
            OnboardingSession.owner_id == owner_id
        )
    ).all()
    if any(status == APPROVED for _, status in rows):
        return True
    case_ids = [cid for cid, _ in rows]
    if not case_ids:
        return False
    return (
        session.exec(
            select(DecisionRow.decision_id)
            .where(
                col(DecisionRow.case_id).in_(case_ids),
                DecisionRow.outcome == "GREEN",
            )
            .limit(1)
        ).first()
        is not None
    )


def has_bank_account(session: Session, owner_id: uuid.UUID) -> bool:
    """True if the user holds a bank account: AML monitoring keeps its owner on record."""
    return (
        session.exec(
            select(BankAccount.account_id)
            .where(BankAccount.owner_id == owner_id)
            .limit(1)
        ).first()
        is not None
    )


def has_session_in_progress(session: Session, owner_id: uuid.UUID) -> bool:
    """True while a checks worker or a reviewer holds one of the applicant's sessions.
    Deletion waits: a reviewer's approval opens an account for this user."""
    return (
        session.exec(
            select(OnboardingSession.case_id)
            .where(
                OnboardingSession.owner_id == owner_id,
                col(OnboardingSession.status).in_([SUBMITTED, IN_REVIEW]),
            )
            .limit(1)
        ).first()
        is not None
    )


def _case_capture_ids(session: Session, row: OnboardingSession) -> set[str]:
    ids = {
        c
        for c in (row.front_capture_id, row.back_capture_id, row.liveness_capture_id)
        if c is not None
    }
    ids.update(
        session.exec(
            select(CardField.capture_id).where(CardField.case_id == row.case_id)
        ).all()
    )
    ids.update(
        session.exec(
            select(FaceEmbedding.capture_id).where(FaceEmbedding.case_id == row.case_id)
        ).all()
    )
    for refs in session.exec(
        select(CheckRun.input_refs).where(CheckRun.case_id == row.case_id)
    ).all():
        ids.update(v for v in refs.values() if isinstance(v, str))
    return ids


def _unshared_capture_ids(
    session: Session, case_id: str, capture_ids: set[str]
) -> set[str]:
    if not capture_ids:
        return set()
    rows = session.exec(
        select(
            OnboardingSession.front_capture_id,
            OnboardingSession.back_capture_id,
            OnboardingSession.liveness_capture_id,
        ).where(
            OnboardingSession.case_id != case_id,
            or_(
                col(OnboardingSession.front_capture_id).in_(capture_ids),
                col(OnboardingSession.back_capture_id).in_(capture_ids),
                col(OnboardingSession.liveness_capture_id).in_(capture_ids),
            ),
        )
    ).all()
    return capture_ids - {c for trio in rows for c in trio if c is not None}


def erase_onboarding(
    session: Session,
    case_id: str,
    reason: EraseReason,
    *,
    store: ImageStore | None = None,
    pending_blobs: list[str] | None = None,
) -> bool:
    """Erase sensitive identity data for one onboarding session.

    Commits DB changes in one transaction and deletes store blobs afterwards unless
    `pending_blobs` is given (for `app.api.idempotency.once()`, which owns the commit).
    """
    row = session.exec(
        select(OnboardingSession)
        .where(OnboardingSession.case_id == case_id)
        .with_for_update(key_share=True)
    ).one_or_none()
    if row is None:
        return False

    audit_join = col(AuditEventRow.payload_ref) == col(AuditPayloadRow.payload_ref)
    case_expr = col(AuditPayloadRow.payload).op("->>")("case_id")
    already_erased = (
        session.exec(
            select(AuditEventRow.seq)
            .join(AuditPayloadRow, audit_join)
            .where(AuditEventRow.type == PRIVACY_ERASED, case_expr == case_id)
            .limit(1)
        ).first()
        is not None
    )

    capture_ids = _unshared_capture_ids(
        session, case_id, _case_capture_ids(session, row)
    )
    img_store = store or _default_store()
    blob_refs = [
        ref for cid in sorted(capture_ids) for ref in capture_blob_refs(img_store, cid)
    ]

    session.exec(delete(CardField).where(col(CardField.case_id) == case_id))
    session.exec(delete(FaceEmbedding).where(col(FaceEmbedding.case_id) == case_id))
    row.front_capture_id = row.back_capture_id = row.liveness_capture_id = None
    session.add(row)
    session.flush()
    if capture_ids:
        session.exec(delete(Capture).where(col(Capture.id).in_(capture_ids)))

    audit = SqlAuditLog(session)
    for ref in session.exec(
        select(AuditPayloadRow.payload_ref)
        .join(AuditEventRow, audit_join)
        .where(
            AuditEventRow.type != PRIVACY_ERASED,
            col(AuditPayloadRow.payload).is_not(None),
            case_expr == case_id,
        )
    ).all():
        audit.erase_payload(ref)

    if not already_erased:
        actor = (
            "system:retention" if reason == "retention" else f"applicant:{row.owner_id}"
        )
        audit.append(
            actor=actor,
            event_type=PRIVACY_ERASED,
            payload={"case_id": case_id, "reason": reason},
        )
    session.flush()

    if pending_blobs is not None:
        pending_blobs.extend(blob_refs)
    else:
        session.commit()
        delete_blobs(img_store, blob_refs)
    return not already_erased


def erase_and_delete_user(
    session: Session,
    user_id: uuid.UUID,
    *,
    actor: str,
    store: ImageStore | None = None,
) -> bool:
    """Enforce the 5-year AML legal hold, erase onboarding sessions & draft captures,
    record an audit event, delete the User row, and remove encrypted blobs after commit.

    Returns False when the user does not exist (e.g. already deleted concurrently).
    Raises LegalHoldError or SessionInProgressError when deletion must be refused.
    """
    user = session.exec(
        select(User)
        .where(User.id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one_or_none()
    if user is None:
        return False

    if has_verified_session(session, user_id) or has_bank_account(session, user_id):
        session.rollback()
        raise LegalHoldError("Account is under a 5-year AML legal retention hold")
    if has_session_in_progress(session, user_id):
        session.rollback()
        raise SessionInProgressError("Onboarding verification is currently in progress")

    img_store = store or _default_store()
    pending_blobs: list[str] = []

    case_ids = list(
        session.exec(
            select(OnboardingSession.case_id).where(
                OnboardingSession.owner_id == user_id
            )
        ).all()
    )
    erased_sessions = 0
    for cid in case_ids:
        if erase_onboarding(
            session, cid, "request", store=img_store, pending_blobs=pending_blobs
        ):
            erased_sessions += 1

    draft_capture_ids = list(
        session.exec(select(Capture.id).where(Capture.owner_id == user_id)).all()
    )
    if draft_capture_ids:
        shared_rows = session.exec(
            select(
                OnboardingSession.front_capture_id,
                OnboardingSession.back_capture_id,
                OnboardingSession.liveness_capture_id,
            ).where(
                OnboardingSession.owner_id != user_id,
                or_(
                    col(OnboardingSession.front_capture_id).in_(draft_capture_ids),
                    col(OnboardingSession.back_capture_id).in_(draft_capture_ids),
                    col(OnboardingSession.liveness_capture_id).in_(draft_capture_ids),
                ),
            )
        ).all()
        shared = {c for trio in shared_rows for c in trio if c is not None}
        draft_capture_ids = [cid for cid in draft_capture_ids if cid not in shared]
        for cap_id in sorted(draft_capture_ids):
            pending_blobs.extend(capture_blob_refs(img_store, cap_id))
        if draft_capture_ids:
            session.exec(delete(Capture).where(col(Capture.id).in_(draft_capture_ids)))

    SqlAuditLog(session).append(
        actor=actor,
        event_type=ACCOUNT_DELETED,
        payload={
            "user_id": str(user_id),
            "erased_sessions": erased_sessions,
            "erased_draft_captures": len(draft_capture_ids),
        },
    )
    session.delete(user)
    session.commit()
    delete_blobs(img_store, pending_blobs)
    return True


def run_retention(session: Session, *, store: ImageStore | None = None) -> int:
    """Find sessions past retention using database time and erase each one."""
    now: datetime = session.exec(select(func.now())).one()
    erased_cases = {
        cid
        for cid in session.exec(
            select(col(AuditPayloadRow.payload).op("->>")("case_id"))
            .join(
                AuditEventRow,
                col(AuditEventRow.payload_ref) == col(AuditPayloadRow.payload_ref),
            )
            .where(
                AuditEventRow.type == PRIVACY_ERASED,
                col(AuditPayloadRow.payload).is_not(None),
            )
        ).all()
        if cid is not None
    }
    stmt = select(OnboardingSession)
    if erased_cases:
        stmt = stmt.where(col(OnboardingSession.case_id).notin_(erased_cases))
    candidates = list(session.exec(stmt).all())
    if not candidates:
        return 0

    case_ids = [s.case_id for s in candidates]
    green_cases = set(
        session.exec(
            select(DecisionRow.case_id).where(
                col(DecisionRow.case_id).in_(case_ids),
                DecisionRow.outcome == "GREEN",
            )
        ).all()
    )
    latest_rows = session.exec(
        select(
            DecisionRow.case_id,
            DecisionRow.decided_by,
            DecisionRow.outcome,
            DecisionRow.created_at,
        )
        .where(col(DecisionRow.case_id).in_(case_ids))
        .distinct(col(DecisionRow.case_id))
        .order_by(
            col(DecisionRow.case_id),
            col(DecisionRow.created_at).desc(),
            col(DecisionRow.decision_id).desc(),
        )
    ).all()
    latest = {cid: (by, out, at) for cid, by, out, at in latest_rows}

    # plain values: the commits below expire the ORM rows
    scanned = [(s.case_id, s.status, s.updated_at) for s in candidates]
    erased = 0
    for case_id, status, updated_at in scanned:
        if case_id not in green_cases and is_past_retention(
            now=now,
            status=status,
            updated_at=updated_at,
            latest_decision=latest.get(case_id),
        ):
            # The scan ran without locks, and a worker may have resumed or decided the case
            # since: decide again under its row lock, which the worker's own lock waits for
            if not _still_past_retention(session, case_id, now):
                session.commit()  # releases the row lock; nothing was written
                continue
            if erase_onboarding(session, case_id, "retention", store=store):
                erased += 1
    return erased


def _still_past_retention(session: Session, case_id: str, now: datetime) -> bool:
    row = session.exec(
        select(OnboardingSession)
        .where(OnboardingSession.case_id == case_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    ).one_or_none()
    if row is None:
        return False
    decisions = session.exec(
        select(
            DecisionRow.decided_by,
            DecisionRow.outcome,
            DecisionRow.created_at,
        )
        .where(DecisionRow.case_id == case_id)
        .order_by(
            col(DecisionRow.created_at).desc(),
            col(DecisionRow.decision_id).desc(),
        )
    ).all()
    if any(outcome == "GREEN" for _, outcome, _ in decisions):
        return False
    latest: tuple[str, str, datetime] | None = None
    if decisions:
        by, outcome, at = decisions[0]
        latest = (by, outcome, at)
    return is_past_retention(
        now=now,
        status=row.status,
        updated_at=row.updated_at,
        latest_decision=latest,
    )
