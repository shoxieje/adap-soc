"""The onboarding run end to end on real Postgres: submit captures, the checks worker runs
#1-#10 and policy, the outcome is stored, decided once and audited.

No weights and no images here, so every check returns `error`: policy sends the case to a
reviewer (AMBER), which is the path this test needs."""

import uuid
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlmodel import Session, select

from app import jobs
from app import onboarding as app_onboarding
from app.api.routes import onboarding as onboarding_routes
from app.core.config import settings
from app.core.db import engine
from app.models import (
    AuditEventRow,
    Capture,
    CaptureKind,
    CheckRun,
    DecisionRow,
    OnboardingSession,
    ReviewCase,
    Trace,
    User,
)
from app.onboarding_identity import SqlOnboardingIdentity
from ekyc.checks.base import StubCheck
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service import onboarding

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


def _count_onboarding_jobs(case_id: str) -> int:
    with Session(engine) as other:
        return int(
            other.connection()
            .execute(
                text(
                    "SELECT count(*) FROM procrastinate_jobs "
                    "WHERE task_name = :task AND lock = :lock"
                ).bindparams(task=jobs.FINISH_ONBOARDING, lock=case_id)
            )
            .scalar_one()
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

    render = app_onboarding.render_review_explanation

    def render_after_commit(
        request: app_onboarding.ReviewExplanationInput,
    ) -> str:
        with Session(engine) as committed:
            assert committed.exec(
                select(DecisionRow).where(DecisionRow.case_id == case_id)
            ).one()
            review = committed.get(ReviewCase, case_id)
            assert review is not None and review.onboarding_summary is None
        return render(request)

    monkeypatch.setattr(
        app_onboarding, "render_review_explanation", render_after_commit
    )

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
    assert summary.startswith("Vàng, cần thẩm định:")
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


def test_r1b_resubmits_new_card_once_and_reuses_the_original_selfie(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class SyntheticOCR:
        name = "ocr"
        number = 2

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            return (
                StubCheck(self.name, self.number)
                .run(inp, cfg)
                .model_copy(update={"status": "pass", "reasons": [], "evidence": {}})
            )

    original = _captures(db, settings.EMAIL_TEST_USER)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")

    class GlareDetected(StubCheck):
        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            return (
                super()
                .run(inp, cfg)
                .model_copy(
                    update={
                        "status": "fail",
                        "reasons": ["GLARE_DETECTED"],
                        "evidence": {},
                    }
                )
            )

    monkeypatch.setattr(
        onboarding,
        "ONBOARDING_CHECKS",
        {
            **ONBOARDING_CHECKS,
            "ocr": SyntheticOCR(),
            "quality_gate": GlareDetected("quality_gate", 1),
        },
    )

    def fields(identity: SqlOnboardingIdentity) -> dict[str, str]:
        values = {"full_name": "Mẫu Hồ Sơ", "id_number": "000000000001"}
        if identity.current.front_capture_id != original["card_front"]:
            values |= {"dob": "01/01/2001", "sex": "Nam", "expiry_date": "01/01/2040"}
        return values

    monkeypatch.setattr(SqlOnboardingIdentity, "read_fields", fields)
    headers = normal_user_token_headers
    submitted = _post(client, "", headers, json=original)
    assert submitted.status_code == 200
    case_id = submitted.json()["case_id"]
    db.expire_all()
    submitted_row = db.get(OnboardingSession, case_id)
    assert submitted_row is not None and submitted_row.submitted_at is not None
    jobs.jobs_app.run_worker(queues=[jobs.CHECKS], wait=False)
    assert client.get(f"{API}/{case_id}", headers=headers).json() == {
        "case_id": case_id,
        "status": "retake",
        "message": "Vui lòng chụp lại hai mặt thẻ. Tránh ánh sáng phản chiếu trên thẻ.",
    }
    assert (
        db.exec(select(DecisionRow).where(DecisionRow.case_id == case_id)).first()
        is None
    )
    assert db.get(ReviewCase, case_id) is None
    db.expire_all()
    retake_row = db.get(OnboardingSession, case_id)
    assert retake_row is not None and retake_row.id_number_hash is not None
    retake_trace = db.exec(
        select(Trace).where(Trace.name == "onboarding.run", Trace.subject_id == case_id)
    ).one()
    assert retake_trace.outcome == "retake"

    new_captures = _captures(db, settings.EMAIL_TEST_USER)
    path = f"/{case_id}/card"
    for reuse_payload in (
        {"card_front": original["card_front"], "card_back": new_captures["card_back"]},
        {"card_front": new_captures["card_front"], "card_back": original["card_back"]},
    ):
        rejected = _post(client, path, headers, json=reuse_payload)
        assert rejected.status_code == 422
        assert rejected.json()["detail"]["code"] == "RETAKE_REQUIRES_NEW_CARD"

    payload = {k: new_captures[k] for k in ("card_front", "card_back")}
    write_headers = {**headers, "Idempotency-Key": uuid.uuid4().hex}
    for _ in range(2):
        response = client.post(f"{API}{path}", headers=write_headers, json=payload)
        assert response.status_code == 200
        assert response.json() == {
            "case_id": case_id,
            "status": "submitted",
            "message": "Hồ sơ đang được xử lý.",
        }

    db.expire_all()
    resubmitted_row = db.get(OnboardingSession, case_id)
    assert resubmitted_row is not None and resubmitted_row.id_number_hash is None

    jobs.jobs_app.run_worker(queues=[jobs.CHECKS], wait=False)
    db.expire_all()
    row = db.get(OnboardingSession, case_id)
    assert row is not None and row.status == "in_review"
    assert row.card_retakes == 1 and row.retake_hint is None
    assert row.front_capture_id == new_captures["card_front"]
    assert row.back_capture_id == new_captures["card_back"]
    assert row.liveness_capture_id == original["liveness_capture"]
    assert (
        len(db.exec(select(DecisionRow).where(DecisionRow.case_id == case_id)).all())
        == 1
    )
    assert len(db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).all()) == 20


def test_rolled_back_submit_leaves_no_job(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ids = _captures(db, settings.EMAIL_TEST_USER)
    seen_case_ids: list[str] = []

    def fail_after_enqueue(s: OnboardingSession) -> Any:
        seen_case_ids.append(s.case_id)
        raise RuntimeError("abort before commit")

    monkeypatch.setattr(onboarding_routes, "_public", fail_after_enqueue)
    with pytest.raises(RuntimeError, match="abort before commit"):
        _post(client, "", normal_user_token_headers, json=ids)

    assert len(seen_case_ids) == 1
    case_id = seen_case_ids[0]
    db.expire_all()
    assert db.get(OnboardingSession, case_id) is None
    assert _count_onboarding_jobs(case_id) == 0


def test_committed_submit_hides_job_until_commit_then_leaves_one_job(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    ids = _captures(db, settings.EMAIL_TEST_USER)
    real_public = onboarding_routes._public
    mid_tx_counts: list[int] = []

    def observe_before_commit(s: OnboardingSession) -> Any:
        mid_tx_counts.append(_count_onboarding_jobs(s.case_id))
        return real_public(s)

    monkeypatch.setattr(onboarding_routes, "_public", observe_before_commit)
    key = uuid.uuid4().hex
    headers = {**normal_user_token_headers, "Idempotency-Key": key}
    response = client.post(API, headers=headers, json=ids)
    assert response.status_code == 200
    case_id = response.json()["case_id"]
    assert mid_tx_counts == [0]
    assert _count_onboarding_jobs(case_id) == 1

    retry = client.post(API, headers=headers, json=ids)
    assert retry.status_code == 200 and retry.json() == response.json()
    assert _count_onboarding_jobs(case_id) == 1

    jobs.jobs_app.run_worker(queues=[jobs.CHECKS], wait=False)
