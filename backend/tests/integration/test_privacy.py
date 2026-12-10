"""Integration tests for PDPA retention job, `erase_onboarding`, and `POST /users/me/erase`."""

import uuid
from datetime import datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func
from sqlmodel import Session, col, select

from app import crud, jobs, privacy
from app.api.routes.captures import get_store
from app.core.config import settings
from app.core.db import engine
from app.models import (
    FACE_EMBEDDING_DIM,
    AuditEventRow,
    AuditPayloadRow,
    Capture,
    CaptureKind,
    CardField,
    CheckRun,
    DecisionRow,
    FaceEmbedding,
    OnboardingSession,
    ReviewCase,
    User,
    UserCreate,
)
from app.onboarding import APPROVED
from app.privacy import ACCOUNT_DELETED, PRIVACY_ERASED, erase_onboarding
from app.stores.audit import SqlAuditLog
from ekyc.audit.verify import verify_database
from ekyc.capture.card import ingest_card
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, StoreError, new_ref
from tests.integration.utils.user import user_authentication_headers
from tests.integration.utils.utils import random_lower_string, random_password
from tests.media import make_jpeg


def _db_url() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def _applicant(client: TestClient, db: Session) -> tuple[dict[str, str], uuid.UUID]:
    email = f"{random_lower_string()}@example.com"
    password = random_password()
    user = crud.create_user(
        session=db, user_create=UserCreate(email=email, password=password)
    )
    return user_authentication_headers(
        client=client, email=email, password=password
    ), user.id


def _seed_case(
    db: Session,
    store: ImageStore,
    owner_id: uuid.UUID,
    *,
    status: str,
    updated_at: datetime,
    submitted_at: datetime | None,
    decision: tuple[str, str, str | None, datetime] | None = None,
) -> tuple[str, list[str], str]:
    """Create a full onboarding case with encrypted image blobs, CardField, FaceEmbedding,
    CheckRun, optional DecisionRow/ReviewCase, and an audit event."""
    front = ingest_card(store, make_jpeg(640, 480), "front")
    back = ingest_card(store, make_jpeg(640, 480), "back")
    frame_ref, still_ref = new_ref("img"), new_ref("img")
    store.put(frame_ref, b"frame-jpeg")
    store.put(still_ref, b"still-jpeg")
    live = LivenessCapture(
        capture_id=new_capture_id(),
        session_nonce=str(uuid.uuid4()),
        challenge=["turn_left", "straight"],
        still=still_ref,
        frames=[LivenessFrame(t_ms=0, image=frame_ref)],
        decode_fps=10,
        duration_ms=200,
        width=640,
        height=480,
    )
    save_capture(store, live)

    for cid, kind in (
        (front.capture_id, CaptureKind.card_front),
        (back.capture_id, CaptureKind.card_back),
        (live.capture_id, CaptureKind.liveness),
    ):
        db.add(Capture(id=cid, owner_id=owner_id, kind=kind))

    case_id = f"case-priv-{uuid.uuid4().hex[:12]}"
    id_hash = uuid.uuid4().hex + uuid.uuid4().hex
    db.add(
        OnboardingSession(
            case_id=case_id,
            owner_id=owner_id,
            status=status,
            id_number_hash=id_hash,
            submitted_at=submitted_at,
            front_capture_id=front.capture_id,
            back_capture_id=back.capture_id,
            liveness_capture_id=live.capture_id,
            created_at=updated_at,
            updated_at=updated_at,
        )
    )
    run = CheckRun(
        case_id=case_id,
        owner_id=owner_id,
        source="app",
        trace_id=uuid.uuid4().hex,
        check_name="ocr",
        input_refs={
            "card_front": front.capture_id,
            "card_back": back.capture_id,
            "liveness_capture": live.capture_id,
        },
        input_hash="a" * 64,
        status="pass",
        score=0.95,
        direction="higher_is_safer",
        reasons=[],
        evidence={},
        model_version="test/v1",
        latency_ms=10,
        timings_ms={},
        cold_start=False,
        content_hash="b" * 64,
    )
    db.add(run)
    db.flush()
    db.add(
        CardField(
            case_id=case_id,
            owner_id=owner_id,
            capture_id=front.capture_id,
            check_run_id=run.id,
            field="id_number",
            ocr_value=b"ciphertext",
            ocr_confidence=0.98,
        )
    )
    db.add(
        FaceEmbedding(
            case_id=case_id,
            owner_id=owner_id,
            capture_id=live.capture_id,
            source="app",
            id_number_hash=id_hash,
            embedding=[0.0] * FACE_EMBEDDING_DIM,
            model_version="test/v1",
        )
    )
    if decision is not None:
        decided_by, outcome, action, decided_at = decision
        did = f"dec-{uuid.uuid4().hex[:16]}"
        db.add(
            DecisionRow(
                decision_id=did,
                case_id=case_id,
                outcome=outcome,
                decided_by=decided_by,
                rule_trace=[],
                flags=[],
                policy_version="test-v1",
                reviewer_id="rev-1" if decided_by == "reviewer" else None,
                reason_code="TEST" if decided_by == "reviewer" else None,
                action=action,
                created_at=decided_at,
            )
        )
        if decided_by == "reviewer":
            db.add(
                ReviewCase(
                    case_id=case_id,
                    kind="onboarding",
                    status="decided",
                    opened_at=decided_at,
                    applicant_id=str(owner_id),
                    decision_id=did,
                )
            )
    ev = SqlAuditLog(db).append(
        actor="system:onboarding",
        event_type="onboarding.decided",
        payload={"case_id": case_id, "outcome": status},
    )
    db.commit()
    blob_refs = [
        front.image,
        f"cap-{front.capture_id}",
        back.image,
        f"cap-{back.capture_id}",
        frame_ref,
        still_ref,
        f"cap-{live.capture_id}",
    ]
    return case_id, blob_refs, ev.payload_ref


def _erased_events(db: Session, case_id: str) -> list[dict[str, Any]]:
    rows = db.exec(
        select(AuditPayloadRow.payload)
        .join(
            AuditEventRow,
            col(AuditEventRow.payload_ref) == col(AuditPayloadRow.payload_ref),
        )
        .where(AuditEventRow.type == PRIVACY_ERASED)
    ).all()
    return [dict(p) for p in rows if p is not None and p.get("case_id") == case_id]


def test_retention_job_erases_expired_and_keeps_recent_and_verified(
    client: TestClient, db: Session
) -> None:
    store = get_store()
    _, owner = _applicant(client, db)
    _, other = _applicant(client, db)
    now: datetime = db.exec(select(func.now())).one()

    old_abandoned, old_ab_blobs, old_ab_aud = _seed_case(
        db,
        store,
        owner,
        status="in_progress",
        updated_at=now - timedelta(days=31),
        submitted_at=None,
    )
    fresh_abandoned, fresh_ab_blobs, fresh_ab_aud = _seed_case(
        db,
        store,
        owner,
        status="in_progress",
        updated_at=now - timedelta(days=29),
        submitted_at=None,
    )
    old_retake, old_ret_blobs, old_ret_aud = _seed_case(
        db,
        store,
        owner,
        status="retake",
        updated_at=now - timedelta(days=31),
        submitted_at=now - timedelta(days=32),
    )
    fresh_retake, fresh_ret_blobs, fresh_ret_aud = _seed_case(
        db,
        store,
        owner,
        status="retake",
        updated_at=now - timedelta(days=29),
        submitted_at=now - timedelta(days=35),
    )
    old_req_docs, old_req_blobs, old_req_aud = _seed_case(
        db,
        store,
        owner,
        status="in_review",
        updated_at=now - timedelta(days=5),
        submitted_at=now - timedelta(days=35),
        decision=("reviewer", "AMBER", "request_documents", now - timedelta(days=31)),
    )
    fresh_req_docs, fresh_req_blobs, fresh_req_aud = _seed_case(
        db,
        store,
        owner,
        status="in_review",
        updated_at=now - timedelta(days=5),
        submitted_at=now - timedelta(days=35),
        decision=("reviewer", "AMBER", "request_documents", now - timedelta(days=29)),
    )
    old_rejected, old_rej_blobs, old_rej_aud = _seed_case(
        db,
        store,
        owner,
        status="in_review",
        updated_at=now - timedelta(days=91),
        submitted_at=now - timedelta(days=92),
        decision=("reviewer", "RED", "reject", now - timedelta(days=91)),
    )
    verified, ver_blobs, ver_aud = _seed_case(
        db,
        store,
        owner,
        status="approved",
        updated_at=now - timedelta(days=400),
        submitted_at=now - timedelta(days=400),
        decision=("policy", "GREEN", None, now - timedelta(days=400)),
    )
    other_case, other_blobs, _ = _seed_case(
        db,
        store,
        other,
        status="in_progress",
        updated_at=now - timedelta(days=10),
        submitted_at=None,
    )

    jobs.retention_erase(0)
    db.expire_all()

    for cid, blobs, aud_ref in (
        (old_abandoned, old_ab_blobs, old_ab_aud),
        (old_retake, old_ret_blobs, old_ret_aud),
        (old_req_docs, old_req_blobs, old_req_aud),
        (old_rejected, old_rej_blobs, old_rej_aud),
    ):
        for ref in blobs:
            with pytest.raises(StoreError):
                store.get(ref)
        cap_ids = [r.removeprefix("cap-") for r in blobs if r.startswith("cap-")]
        assert db.exec(select(Capture).where(col(Capture.id).in_(cap_ids))).all() == []
        assert db.exec(select(CardField).where(CardField.case_id == cid)).all() == []
        assert (
            db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == cid)).all()
            == []
        )
        sess = db.get(OnboardingSession, cid)
        assert sess is not None and sess.id_number_hash is not None
        assert sess.front_capture_id is None and sess.liveness_capture_id is None
        assert db.exec(select(CheckRun).where(CheckRun.case_id == cid)).all() != []
        aud = db.get(AuditPayloadRow, aud_ref)
        assert aud is not None and aud.payload is None and aud.erased_at is not None
        assert _erased_events(db, cid) == [{"case_id": cid, "reason": "retention"}]

    assert db.get(ReviewCase, old_rejected) is not None
    assert (
        db.exec(select(DecisionRow).where(DecisionRow.case_id == old_rejected)).all()
        != []
    )

    for cid, blobs, aud_ref in (
        (fresh_abandoned, fresh_ab_blobs, fresh_ab_aud),
        (fresh_retake, fresh_ret_blobs, fresh_ret_aud),
        (fresh_req_docs, fresh_req_blobs, fresh_req_aud),
        (verified, ver_blobs, ver_aud),
    ):
        for ref in blobs:
            assert store.get(ref)
        assert db.exec(select(CardField).where(CardField.case_id == cid)).all() != []
        assert (
            db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == cid)).all()
            != []
        )
        aud = db.get(AuditPayloadRow, aud_ref)
        assert aud is not None and aud.payload is not None
        assert _erased_events(db, cid) == []

    for ref in other_blobs:
        assert store.get(ref)
    assert db.exec(select(CardField).where(CardField.case_id == other_case)).all() != []

    _, _, broken = verify_database(_db_url())
    assert broken is None


def test_erase_onboarding_twice_is_idempotent(client: TestClient, db: Session) -> None:
    store = get_store()
    _, owner = _applicant(client, db)
    now: datetime = db.exec(select(func.now())).one()
    cid, blobs, _ = _seed_case(
        db,
        store,
        owner,
        status="in_progress",
        updated_at=now - timedelta(days=40),
        submitted_at=None,
    )
    # Half-erased disk state before first call is fine.
    store.delete(blobs[0])
    assert erase_onboarding(db, cid, "retention", store=store) is True
    assert erase_onboarding(db, cid, "retention", store=store) is False
    for ref in blobs:
        with pytest.raises(StoreError):
            store.get(ref)
    assert _erased_events(db, cid) == [{"case_id": cid, "reason": "retention"}]
    _, _, broken = verify_database(_db_url())
    assert broken is None


def test_erase_me_route_erases_own_sessions_and_enforces_legal_hold(
    client: TestClient, db: Session
) -> None:
    store = get_store()
    headers_a, user_a = _applicant(client, db)
    headers_b, user_b = _applicant(client, db)
    headers_v, user_v = _applicant(client, db)
    now: datetime = db.exec(select(func.now())).one()

    cid_a, blobs_a, aud_a = _seed_case(
        db, store, user_a, status="in_progress", updated_at=now, submitted_at=None
    )
    cid_sub, blobs_sub, aud_sub = _seed_case(
        db, store, user_a, status="submitted", updated_at=now, submitted_at=now
    )
    cid_b, blobs_b, _ = _seed_case(
        db, store, user_b, status="in_progress", updated_at=now, submitted_at=None
    )
    cid_v, blobs_v, aud_v = _seed_case(
        db,
        store,
        user_v,
        status="in_review",
        updated_at=now,
        submitted_at=now,
        decision=("reviewer", "GREEN", "approve", now),
    )

    url = f"{settings.API_V1_STR}/users/me/erase"
    key = uuid.uuid4().hex
    r1 = client.post(url, headers={**headers_a, "Idempotency-Key": key})
    assert r1.status_code == 200 and r1.json() == {"erased": 1}
    r2 = client.post(url, headers={**headers_a, "Idempotency-Key": key})
    assert r2.status_code == 200 and r2.json() == {"erased": 1}

    db.expire_all()
    for ref in blobs_a:
        with pytest.raises(StoreError):
            store.get(ref)
    assert db.exec(select(CardField).where(CardField.case_id == cid_a)).all() == []
    assert (
        db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == cid_a)).all() == []
    )
    aud = db.get(AuditPayloadRow, aud_a)
    assert aud is not None and aud.payload is None
    assert _erased_events(db, cid_a) == [{"case_id": cid_a, "reason": "request"}]

    # Submitted session (checks worker owns it right now) is skipped.
    for ref in blobs_sub:
        assert store.get(ref)
    assert db.exec(select(CardField).where(CardField.case_id == cid_sub)).all() != []
    assert (
        db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == cid_sub)).all()
        != []
    )
    aud_row_sub = db.get(AuditPayloadRow, aud_sub)
    assert aud_row_sub is not None and aud_row_sub.payload is not None
    assert _erased_events(db, cid_sub) == []

    # Another user's session is untouched.
    for ref in blobs_b:
        assert store.get(ref)
    assert db.exec(select(CardField).where(CardField.case_id == cid_b)).all() != []

    # Verified applicant is on 5-year AML legal hold.
    rv = client.post(url, headers={**headers_v, "Idempotency-Key": uuid.uuid4().hex})
    assert rv.status_code == 409 and rv.json()["detail"] == {"code": "LEGAL_HOLD"}
    for ref in blobs_v:
        assert store.get(ref)
    assert db.exec(select(CardField).where(CardField.case_id == cid_v)).all() != []
    aud_row_v = db.get(AuditPayloadRow, aud_v)
    assert aud_row_v is not None and aud_row_v.payload is not None
    assert _erased_events(db, cid_v) == []

    _, _, broken = verify_database(_db_url())
    assert broken is None


def test_retention_keeps_a_case_a_worker_approved_after_the_scan(
    client: TestClient, db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The job scans without locks; a worker that approves a case before the job reaches it
    must win: the job decides again under the row lock and keeps the case."""
    store = get_store()
    _, owner = _applicant(client, db)
    now: datetime = db.exec(select(func.now())).one()
    case_id, blobs, _ = _seed_case(
        db,
        store,
        owner,
        status="retake",
        updated_at=now - timedelta(days=31),
        submitted_at=now - timedelta(days=32),
    )
    real = privacy._still_past_retention

    def approved_meanwhile(session: Session, cid: str, at: datetime) -> bool:
        if cid == case_id:
            with Session(engine) as worker:
                row = worker.get(OnboardingSession, cid)
                assert row is not None
                row.status = APPROVED
                worker.add(row)
                worker.commit()
        return real(session, cid, at)

    monkeypatch.setattr(privacy, "_still_past_retention", approved_meanwhile)
    with Session(engine) as job:
        privacy.run_retention(job, store=store)

    db.expire_all()
    row = db.get(OnboardingSession, case_id)
    assert row is not None and row.front_capture_id is not None
    assert _erased_events(db, case_id) == []
    for ref in blobs:
        store.get(ref)  # still there


def test_delete_user_me_enforces_legal_hold_and_erases_blobs(
    client: TestClient, db: Session
) -> None:
    store = get_store()
    headers_v, user_v = _applicant(client, db)
    headers_s, user_s = _applicant(client, db)
    headers_u, user_u = _applicant(client, db)
    now: datetime = db.exec(select(func.now())).one()

    _, blobs_v, _ = _seed_case(
        db,
        store,
        user_v,
        status="approved",
        updated_at=now,
        submitted_at=now,
        decision=("policy", "GREEN", None, now),
    )
    _, blobs_s, _ = _seed_case(
        db, store, user_s, status="submitted", updated_at=now, submitted_at=now
    )
    cid_u, blobs_u, aud_u = _seed_case(
        db, store, user_u, status="in_progress", updated_at=now, submitted_at=None
    )
    # Also seed an unattached draft capture owned by user_u.
    draft = ingest_card(store, make_jpeg(640, 480), "front")
    db.add(Capture(id=draft.capture_id, owner_id=user_u, kind=CaptureKind.card_front))
    db.commit()
    draft_blobs = [draft.image, f"cap-{draft.capture_id}"]

    url = f"{settings.API_V1_STR}/users/me"

    # 1. Verified applicant is blocked by the 5-year AML legal hold.
    rv = client.delete(url, headers=headers_v)
    assert rv.status_code == 409 and rv.json()["detail"] == {"code": "LEGAL_HOLD"}
    db.expire_all()
    assert db.get(User, user_v) is not None
    for ref in blobs_v:
        assert store.get(ref)

    # 2. Applicant with a submitted session in flight cannot delete while checks run.
    rs = client.delete(url, headers=headers_s)
    assert rs.status_code == 409 and rs.json()["detail"] == {
        "code": "SESSION_IN_PROGRESS"
    }
    db.expire_all()
    assert db.get(User, user_s) is not None
    for ref in blobs_s:
        assert store.get(ref)

    # 3. Unverified applicant is deleted together with all session & draft blobs, and audited.
    ru = client.delete(url, headers=headers_u)
    assert ru.status_code == 200 and ru.json() == {
        "message": "User deleted successfully"
    }
    db.expire_all()
    assert db.get(User, user_u) is None
    for ref in (*blobs_u, *draft_blobs):
        with pytest.raises(StoreError):
            store.get(ref)
    aud = db.get(AuditPayloadRow, aud_u)
    assert aud is not None and aud.payload is None
    assert _erased_events(db, cid_u) == [{"case_id": cid_u, "reason": "request"}]
    deleted_events = db.exec(
        select(AuditPayloadRow.payload)
        .join(
            AuditEventRow,
            col(AuditEventRow.payload_ref) == col(AuditPayloadRow.payload_ref),
        )
        .where(AuditEventRow.type == ACCOUNT_DELETED)
    ).all()
    assert any(
        p is not None and p.get("user_id") == str(user_u) for p in deleted_events
    )
    _, _, broken = verify_database(_db_url())
    assert broken is None
