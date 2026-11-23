"""The onboarding run end to end on real Postgres: submit captures, the checks worker runs
#1-#10 and policy, the outcome is stored, decided once and audited.

No weights and no images here, so every check returns `error`: policy sends the case to a
reviewer (AMBER), which is the path this test needs."""

import uuid
from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import jobs
from app.core.config import settings
from app.models import (
    AuditEventRow,
    Capture,
    CaptureKind,
    CheckRun,
    DecisionRow,
    ReviewCase,
    User,
)

API = f"{settings.API_V1_STR}/onboarding/sessions"


def _captures(db: Session, email: str) -> dict[str, str]:
    user = db.exec(select(User).where(User.email == email)).one()
    ids = {k: uuid.uuid4().hex for k in ("card_front", "card_back", "liveness_capture")}
    kinds = {
        "card_front": CaptureKind.card_front,
        "card_back": CaptureKind.card_back,
        "liveness_capture": CaptureKind.liveness,
    }
    for k, cid in ids.items():
        db.add(Capture(id=cid, owner_id=user.id, kind=kinds[k]))
    db.commit()
    return ids


def _post(client: TestClient, path: str, h: dict[str, str], **kw: Any) -> Any:
    return client.post(
        f"{API}{path}", headers={**h, "Idempotency-Key": uuid.uuid4().hex}, **kw
    )


def test_a_submitted_session_is_run_by_the_worker_and_goes_to_a_reviewer(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
    monkeypatch: Any,
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    h = normal_user_token_headers
    r = _post(client, "", h, json=_captures(db, settings.EMAIL_TEST_USER))
    assert r.status_code == 200 and r.json()["status"] == "submitted"
    case_id = r.json()["case_id"]

    jobs.jobs_app.run_worker(queues=[jobs.CHECKS], wait=False)

    shown = client.get(f"{API}/{case_id}", headers=h).json()
    assert shown == {
        "case_id": case_id,
        "status": "in_review",
        "message": "Hồ sơ đang được xem xét.",
    }  # no flag, no score
    (decision,) = db.exec(
        select(DecisionRow).where(DecisionRow.case_id == case_id)
    ).all()
    assert decision.outcome == "AMBER" and decision.decided_by == "policy"
    runs = db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).all()
    assert len(runs) == 10 and {r.trace_id for r in runs} == {decision.trace_id}
    case = db.get(ReviewCase, case_id)
    assert case is not None and case.kind == "onboarding" and case.status == "open"
    review_path = f"{settings.API_V1_STR}/cases/{case_id}"
    assert client.get(review_path, headers=h).status_code == 403
    shown_to_staff = client.get(review_path, headers=superuser_token_headers)
    assert shown_to_staff.status_code == 200
    summary = shown_to_staff.json()["explanation"]["summary"]
    assert summary == case.onboarding_summary
    assert "Hồ sơ cần thẩm định (AMBER)." in summary
    assert (
        db.exec(
            select(AuditEventRow).where(AuditEventRow.trace_id == decision.trace_id)
        )
        .one()
        .type
        == "onboarding.decided"
    )


def test_captures_must_be_the_applicants_own_and_sessions_are_private(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    others = _captures(db, settings.FIRST_SUPERUSER)
    r = _post(client, "", normal_user_token_headers, json=others)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "CAPTURE_NOT_YOURS"
    assert (
        client.get(f"{API}/case-missing", headers=normal_user_token_headers).status_code
        == 404
    )
    assert _post(client, "", superuser_token_headers, json=others).status_code == 403


def test_a_card_resend_is_refused_unless_a_retake_was_asked(
    client: TestClient, normal_user_token_headers: dict[str, str], db: Session
) -> None:
    h = normal_user_token_headers
    ids = _captures(db, settings.EMAIL_TEST_USER)
    case_id = _post(client, "", h, json=ids).json()["case_id"]
    r = _post(
        client,
        f"/{case_id}/card",
        h,
        json={"card_front": ids["card_front"], "card_back": ids["card_back"]},
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NOT_RETAKE"
    jobs.jobs_app.run_worker(queues=[jobs.CHECKS], wait=False)
