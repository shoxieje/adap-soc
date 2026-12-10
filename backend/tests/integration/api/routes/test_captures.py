"""The capture routes (D-033, D-035): card upload, liveness session, clip upload."""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import crud
from app.api.idempotency import request_hash
from app.api.routes.captures import get_store
from app.core.config import settings
from app.core.db import engine
from app.models import Capture, IdempotencyRecord, LivenessSession, UserCreate
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.captures import load_card, load_liveness
from tests.integration.utils.user import user_authentication_headers
from tests.integration.utils.utils import random_lower_string, random_password
from tests.media import make_clip, make_jpeg

API = f"{settings.API_V1_STR}/captures"
# The five flashes at the end of the default six-second clip.
FLASH_TIMES = [(3500 + i * 500, 4000 + i * 500) for i in range(5)]
FLASH_FORM = {"flash_times": json.dumps(FLASH_TIMES)}


def _applicant(client: TestClient, db: Session) -> tuple[dict[str, str], uuid.UUID]:
    email = f"{random_lower_string()}@example.com"
    password = random_password()
    user = crud.create_user(
        session=db, user_create=UserCreate(email=email, password=password)
    )
    return user_authentication_headers(
        client=client, email=email, password=password
    ), user.id


def _post(
    client: TestClient,
    url: str,
    *,
    headers: dict[str, str],
    key: str | None = None,
    **kwargs: object,
) -> Any:
    """A state-changing call: a fresh Idempotency-Key unless the test reuses one."""
    return client.post(
        url,
        headers={**headers, "Idempotency-Key": key or uuid.uuid4().hex},
        **kwargs,  # type: ignore[arg-type]
    )


def _files(**clip: object) -> dict[str, tuple[str, bytes, str]]:
    return {
        "clip": ("clip.webm", make_clip(**clip), "video/webm"),  # type: ignore[arg-type]
        "still": ("still.jpg", make_jpeg(640, 480), "image/jpeg"),
    }


def test_card_upload_reaches_the_store(client: TestClient, db: Session) -> None:
    headers, owner = _applicant(client, db)
    data = make_jpeg(1280, 720)
    r = _post(
        client,
        f"{API}/card/front",
        headers=headers,
        files={"image": ("front.jpg", data, "image/jpeg")},
    )
    assert r.status_code == 200, r.text
    capture_id = r.json()["capture_id"]
    assert r.json()["kind"] == "card_front"
    row = db.get(Capture, capture_id)
    assert row is not None and row.owner_id == owner
    card = load_card(get_store(), capture_id)
    assert card.side == "front"
    assert get_store().get(card.image) == data


def test_card_rejection_answers_with_a_code(client: TestClient, db: Session) -> None:
    headers, _ = _applicant(client, db)
    r = _post(
        client,
        f"{API}/card/back",
        headers=headers,
        files={"image": ("x.jpg", b"not an image", "image/jpeg")},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "IMAGE_FORMAT"}


def test_reviewer_cannot_upload(
    client: TestClient, staff_token_headers: dict[str, str]
) -> None:
    r = _post(
        client,
        f"{API}/card/front",
        headers=staff_token_headers,
        files={"image": ("front.jpg", make_jpeg(1280, 720), "image/jpeg")},
    )
    assert r.status_code == 403


def test_liveness_session_and_upload(client: TestClient, db: Session) -> None:
    headers, owner = _applicant(client, db)
    r = _post(client, f"{API}/liveness/sessions", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    nonce = body["nonce"]
    actions = [s["action"] for s in body["challenge"]]
    assert actions[-1] == "straight"
    assert body["cap_ms"] == 15000
    assert (
        len(body["flash"]["colours"]) == load_thresholds().liveness_clip.flash.segments
    )

    files = {
        "clip": ("clip.webm", make_clip(), "video/webm"),
        "still": ("still.jpg", make_jpeg(640, 480), "image/jpeg"),
    }
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers,
        files=files,
        data=FLASH_FORM,
    )
    assert r.status_code == 200, r.text
    capture = load_liveness(get_store(), r.json()["capture_id"])
    assert capture.session_nonce == nonce
    assert capture.challenge == actions
    assert len(capture.frames) > 50
    row = db.get(LivenessSession, uuid.UUID(nonce))
    assert row is not None
    assert [f.colour for f in capture.flash] == body["flash"]["colours"] == row.flash
    assert [(f.start_ms, f.end_ms) for f in capture.flash] == FLASH_TIMES

    # The nonce is single-use.
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers,
        files=files,
        data=FLASH_FORM,
    )
    assert r.status_code == 404
    assert r.json()["detail"] == {"code": "LIVENESS_SESSION_INVALID"}
    session_row = db.get(LivenessSession, uuid.UUID(nonce))
    assert session_row is not None
    db.refresh(session_row)
    assert session_row.capture_id == capture.capture_id
    assert session_row.owner_id == owner


def test_nonce_of_another_applicant_is_refused(client: TestClient, db: Session) -> None:
    headers_a, _ = _applicant(client, db)
    headers_b, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers_a).json()["nonce"]
    files = {
        "clip": ("clip.webm", make_clip(), "video/webm"),
        "still": ("still.jpg", make_jpeg(640, 480), "image/jpeg"),
    }
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers_b,
        files=files,
        data=FLASH_FORM,
    )
    assert r.status_code == 404


def test_rejected_clip_consumes_the_nonce(client: TestClient, db: Session) -> None:
    files = _files(seconds=16.0)
    headers, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers).json()["nonce"]
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers,
        files=files,
        data=FLASH_FORM,
    )
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "CLIP_TOO_LONG"}
    row = db.get(LivenessSession, uuid.UUID(nonce))
    assert row is not None
    db.refresh(row)
    assert row.rejection == "CLIP_TOO_LONG" and row.consumed_at is not None


def test_expired_session_is_refused(client: TestClient, db: Session) -> None:
    headers, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers).json()["nonce"]
    row = db.get(LivenessSession, uuid.UUID(nonce))
    assert row is not None
    cfg = load_thresholds().liveness_clip
    row.created_at = datetime.now(UTC) - timedelta(
        seconds=cfg.cap_s + cfg.upload_grace_s + 1
    )
    db.add(row)
    db.commit()
    files = {
        "clip": ("clip.webm", make_clip(), "video/webm"),
        "still": ("still.jpg", make_jpeg(640, 480), "image/jpeg"),
    }
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers,
        files=files,
        data=FLASH_FORM,
    )
    assert r.json()["detail"] == {"code": "LIVENESS_SESSION_EXPIRED"}


def test_session_limit(client: TestClient, db: Session) -> None:
    headers, owner = _applicant(client, db)
    limit = load_thresholds().liveness_clip.max_sessions_24h
    for _ in range(limit):
        assert (
            _post(client, f"{API}/liveness/sessions", headers=headers).status_code
            == 200
        )
    r = _post(client, f"{API}/liveness/sessions", headers=headers)
    assert r.status_code == 429
    assert r.json()["detail"] == {"code": "LIVENESS_SESSION_LIMIT"}
    opened = db.exec(
        select(LivenessSession).where(LivenessSession.owner_id == owner)
    ).all()
    assert len(opened) == limit


def test_session_limit_holds_under_concurrent_opens(
    client: TestClient, db: Session
) -> None:
    """Parallel opens must not all read the same count and each insert a session."""
    headers, owner = _applicant(client, db)
    limit = load_thresholds().liveness_clip.max_sessions_24h
    with ThreadPoolExecutor(max_workers=3 * limit) as pool:
        codes = list(
            pool.map(
                lambda _: (
                    _post(
                        client, f"{API}/liveness/sessions", headers=headers
                    ).status_code
                ),
                range(3 * limit),
            )
        )
    assert codes.count(200) == limit
    assert codes.count(429) == 2 * limit
    opened = db.exec(
        select(LivenessSession).where(LivenessSession.owner_id == owner)
    ).all()
    assert len(opened) == limit


# ---- idempotency (D-039): a retry with the same key does the work once


def test_a_retried_card_upload_replays_the_first_answer(
    client: TestClient, db: Session
) -> None:
    headers, owner = _applicant(client, db)
    files = {"image": ("front.jpg", make_jpeg(1280, 720), "image/jpeg")}
    first = _post(
        client, f"{API}/card/front", headers=headers, key="k-card", files=files
    )
    again = _post(
        client, f"{API}/card/front", headers=headers, key="k-card", files=files
    )
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    rows = db.exec(select(Capture).where(Capture.owner_id == owner)).all()
    assert len(rows) == 1


def test_a_key_reused_for_another_request_is_refused(
    client: TestClient, db: Session
) -> None:
    headers, _ = _applicant(client, db)
    r = _post(
        client,
        f"{API}/card/front",
        headers=headers,
        key="k-reuse",
        files={"image": ("a.jpg", make_jpeg(1280, 720), "image/jpeg")},
    )
    assert r.status_code == 200
    for url, image in [
        (f"{API}/card/front", make_jpeg(1280, 721)),  # another image
        (f"{API}/card/back", make_jpeg(1280, 720)),  # another side
    ]:
        r = _post(
            client,
            url,
            headers=headers,
            key="k-reuse",
            files={"image": ("a.jpg", image, "image/jpeg")},
        )
        assert r.status_code == 422
        assert r.json()["detail"] == {"code": "IDEMPOTENCY_KEY_REUSED"}


def test_parallel_retries_with_one_key_do_the_work_once(
    client: TestClient, db: Session
) -> None:
    headers, owner = _applicant(client, db)
    files = {"image": ("front.jpg", make_jpeg(1280, 720), "image/jpeg")}
    with ThreadPoolExecutor(max_workers=6) as pool:
        answers = list(
            pool.map(
                lambda _: _post(
                    client,
                    f"{API}/card/front",
                    headers=headers,
                    key="k-par",
                    files=files,
                ),
                range(6),
            )
        )
    assert {r.status_code for r in answers} == {200}
    assert len({r.json()["capture_id"] for r in answers}) == 1
    rows = db.exec(select(Capture).where(Capture.owner_id == owner)).all()
    assert len(rows) == 1


def test_a_key_still_held_by_a_running_call_answers_in_progress(
    client: TestClient, db: Session
) -> None:
    headers, owner = _applicant(client, db)
    with Session(
        engine
    ) as running:  # a first call that has claimed the key, not finished
        running.add(
            IdempotencyRecord(
                owner_id=owner,
                scope="capture.liveness_session",
                key="k-busy",
                request_hash=request_hash(),
            )
        )
        running.flush()
        r = _post(client, f"{API}/liveness/sessions", headers=headers, key="k-busy")
        running.rollback()
    assert r.status_code == 409
    assert r.json()["detail"] == {"code": "IDEMPOTENCY_IN_PROGRESS"}


def test_a_key_belongs_to_its_owner(client: TestClient, db: Session) -> None:
    headers_a, _ = _applicant(client, db)
    headers_b, _ = _applicant(client, db)
    files = {"image": ("front.jpg", make_jpeg(1280, 720), "image/jpeg")}
    a = _post(client, f"{API}/card/front", headers=headers_a, key="k-own", files=files)
    b = _post(client, f"{API}/card/front", headers=headers_b, key="k-own", files=files)
    assert a.status_code == b.status_code == 200
    assert a.json()["capture_id"] != b.json()["capture_id"]


def test_a_retried_session_open_returns_the_same_session(
    client: TestClient, db: Session
) -> None:
    headers, owner = _applicant(client, db)
    first = _post(client, f"{API}/liveness/sessions", headers=headers, key="k-open")
    again = _post(client, f"{API}/liveness/sessions", headers=headers, key="k-open")
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()
    opened = db.exec(
        select(LivenessSession).where(LivenessSession.owner_id == owner)
    ).all()
    assert len(opened) == 1


def test_a_retried_clip_upload_replays_the_capture(
    client: TestClient, db: Session
) -> None:
    """The response was lost: the retry gets the stored capture, not a spent nonce."""
    headers, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers).json()["nonce"]
    files = _files()
    url = f"{API}/liveness/sessions/{nonce}"
    first = _post(
        client, url, headers=headers, key="k-clip", files=files, data=FLASH_FORM
    )
    again = _post(
        client, url, headers=headers, key="k-clip", files=files, data=FLASH_FORM
    )
    assert first.status_code == again.status_code == 200
    assert again.json() == first.json()


def test_a_retried_rejection_replays_its_code(client: TestClient, db: Session) -> None:
    files = _files(seconds=16.0)
    headers, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers).json()["nonce"]
    url = f"{API}/liveness/sessions/{nonce}"
    for _ in range(2):
        r = _post(
            client, url, headers=headers, key="k-rej", files=files, data=FLASH_FORM
        )
        assert r.status_code == 422
        assert r.json()["detail"] == {"code": "CLIP_TOO_LONG"}


def test_flash_times_off_the_plan_consume_the_nonce(
    client: TestClient, db: Session
) -> None:
    headers, _ = _applicant(client, db)
    nonce = _post(client, f"{API}/liveness/sessions", headers=headers).json()["nonce"]
    r = _post(
        client,
        f"{API}/liveness/sessions/{nonce}",
        headers=headers,
        files=_files(),
        data={"flash_times": json.dumps(FLASH_TIMES[:3])},
    )
    assert r.status_code == 422
    assert r.json()["detail"] == {"code": "FLASH_TIMING"}
    row = db.get(LivenessSession, uuid.UUID(nonce))
    assert row is not None
    db.refresh(row)
    assert row.rejection == "FLASH_TIMING" and row.consumed_at is not None


def test_a_write_without_a_key_is_refused(client: TestClient, db: Session) -> None:
    headers, _ = _applicant(client, db)
    r = client.post(f"{API}/liveness/sessions", headers=headers)
    assert r.status_code == 422
