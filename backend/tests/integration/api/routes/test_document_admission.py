"""Real upload/idempotency/owner boundaries and early human-review submission."""

import io
import uuid

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlmodel import Session, select

from app.core.config import settings
from app.models import Capture, OnboardingSession, User
from tests.media import make_jpeg

API = f"{settings.API_V1_STR}"


def test_clear_unsupported_upload_is_replacement_once_without_id_specific_quality(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from ekyc.checks.base import check_result
    from ekyc.contracts.check import CheckInput, CheckResult
    from ekyc.contracts.thresholds import CheckThreshold
    from ekyc.service import admission
    from ekyc.timing import Timer

    calls = []

    class OtherDocument:
        name = "document_type"
        number = 13

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            calls.append(inp.subject_id)
            return check_result(
                self.name,
                cfg,
                Timer(),
                status="fail",
                score=0.0,
                reasons=["DOCUMENT_UNSUPPORTED"],
                evidence={"front": {"label": "other_document", "confidence": 0.99}},
                model_version="synthetic-test-model",
            )

    def forbidden(*_args: object, **_kwargs: object) -> None:
        raise AssertionError(
            "supported-card quality must not inspect an unsupported document"
        )

    monkeypatch.setattr(admission, "DocumentType", lambda **kwargs: OtherDocument())
    monkeypatch.setattr(admission, "QualityGate", forbidden)
    image = Image.new("RGB", (1200, 600), (236, 242, 236))
    draw = ImageDraw.Draw(image)
    for row in range(8):
        for column in range(16):
            draw.rectangle(
                (40 + column * 65, 40 + row * 65, 75 + column * 65, 60 + row * 65),
                fill=(25, 25, 25),
            )
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    body = {"image": ("mock-non-id.jpg", buffer.getvalue(), "image/jpeg")}
    headers = {**normal_user_token_headers, "Idempotency-Key": uuid.uuid4().hex}
    first = client.post(f"{API}/captures/card/front", headers=headers, files=body)
    repeated = client.post(f"{API}/captures/card/front", headers=headers, files=body)
    assert first.status_code == 200 and repeated.json() == first.json()
    result = first.json()
    assert result["admission"]["action"] == "unsupported"
    assert result["admission"]["quality"]["check"] == "capture_quality"
    assert len(calls) == 1
    assert db.get(Capture, result["capture_id"]) is not None


def test_unusable_upload_is_persisted_once_and_retries_are_bounded(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    headers = normal_user_token_headers
    key = uuid.uuid4().hex
    body = {"image": ("specimen.jpg", make_jpeg(856, 540), "image/jpeg")}
    first = client.post(
        f"{API}/captures/card/front",
        headers={**headers, "Idempotency-Key": key},
        files=body,
    )
    assert first.status_code == 200
    assert first.json()["admission"]["action"] == "retake"
    assert first.json()["admission"]["document"] is None
    repeat = client.post(
        f"{API}/captures/card/front",
        headers={**headers, "Idempotency-Key": key},
        files=body,
    )
    assert repeat.json() == first.json()
    assert db.get(Capture, first.json()["capture_id"]) is not None
    for _ in range(5):
        last = client.post(
            f"{API}/captures/card/front",
            headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
            files=body,
        )
    assert last.json()["admission"]["action"] == "review"


def test_partial_capture_can_request_review_but_cannot_start_normal_verification(
    client: TestClient,
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    user = db.exec(select(User).where(User.email == settings.EMAIL_TEST_USER)).one()
    capture_id = uuid.uuid4().hex
    from app.models import CaptureKind

    db.add(Capture(id=capture_id, owner_id=user.id, kind=CaptureKind.card_front))
    db.commit()
    headers = normal_user_token_headers
    partial = {"card_front": capture_id}
    refused = client.post(
        f"{API}/onboarding/sessions",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json=partial,
    )
    assert refused.status_code == 422
    accepted = client.post(
        f"{API}/onboarding/sessions",
        headers={**headers, "Idempotency-Key": uuid.uuid4().hex},
        json={**partial, "review_requested": True},
    )
    assert accepted.status_code == 200
    case = db.get(OnboardingSession, accepted.json()["case_id"])
    assert case is not None and case.review_requested
    assert case.status == "submitted" and case.liveness_capture_id is None
