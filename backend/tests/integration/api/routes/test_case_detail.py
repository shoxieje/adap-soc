"""Integration tests on real Postgres for staff queue titles and case page detail."""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app import jobs
from app.bank import to_usd
from app.core.config import settings
from app.models import (
    BusinessClock,
    Capture,
    CaptureKind,
    CardField,
    CheckRun,
    OnboardingSession,
    Trace,
)
from app.stores.cases import SqlCaseStore
from ekyc.risk.replay.clock import REPLAY_DAYS
from ekyc.storage.fields import FieldCipher
from tests.integration.api.routes.test_cases import API, _play_a_day
from tests.integration.api.routes.test_replay import synthetic  # noqa: F401
from tests.integration.utils.user import create_random_user


def _add_check_run(
    db: Session,
    *,
    case_id: str,
    owner_id: uuid.UUID,
    check_name: str,
    status: str,
    score: float | None,
    threshold: float | None,
    direction: str,
    reasons: list[str],
    created_at: datetime,
) -> CheckRun:
    row = CheckRun(
        case_id=case_id,
        owner_id=owner_id,
        source="app",
        trace_id=uuid.uuid4().hex[:16],
        check_name=check_name,
        input_refs={},
        input_hash="h",
        status=status,
        score=score,
        direction=direction,
        threshold=threshold,
        reasons=reasons,
        evidence={},
        model_version="test/v1",
        latency_ms=12,
        timings_ms={},
        cold_start=False,
        content_hash="c",
        created_at=created_at,
    )
    db.add(row)
    db.flush()
    return row


def test_queue_titles_and_subtitles_for_onboarding_and_alerts(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    user = create_random_user(db)
    user.full_name = "Trần Thị Mẫu"
    db.add(user)
    named_id = f"onb-{uuid.uuid4().hex[:8]}"
    unnamed_id = f"onb-{uuid.uuid4().hex[:8]}"
    store = SqlCaseStore(db)
    store.open_for_applicant(
        case_id=named_id,
        applicant_id=str(user.id),
        opened_at=datetime(2005, 1, 1, tzinfo=UTC),
    )
    store.open_for_applicant(
        case_id=unnamed_id,
        applicant_id=f"app-{unnamed_id}",
        opened_at=datetime(2005, 1, 2, tzinfo=UTC),
    )
    db.commit()

    onb_queue = client.get(
        API, headers=h, params={"kind": "onboarding", "limit": 500}
    ).json()
    by_id = {item["case"]["case_id"]: item for item in onb_queue}
    assert by_id[named_id]["title"] == "Trần Thị Mẫu"
    assert by_id[named_id]["subtitle"] == "Mở tài khoản"
    assert by_id[unnamed_id]["title"] == unnamed_id
    assert by_id[unnamed_id]["subtitle"] == "Mở tài khoản"

    _play_a_day(client, h)
    alert_queue = client.get(API, headers=h).json()
    assert alert_queue
    for item in alert_queue:
        assert item["title"] == item["alert"]["account_id"]
        assert item["subtitle"] == "Cảnh báo rửa tiền"


def test_onboarding_case_page_returns_applicant_latest_checks_and_decrypted_fields(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    user = create_random_user(db)
    user.full_name = "Nguyễn Văn Mẫu"
    db.add(user)
    front_id = uuid.uuid4().hex[:24]
    db.add(Capture(id=front_id, owner_id=user.id, kind=CaptureKind.card_front))
    case_id = f"onb-{uuid.uuid4().hex[:8]}"
    now = datetime.now(UTC)
    db.add(
        OnboardingSession(
            case_id=case_id,
            owner_id=user.id,
            status="in_review",
            front_capture_id=front_id,
        )
    )
    SqlCaseStore(db).open_for_applicant(
        case_id=case_id, applicant_id=str(user.id), opened_at=now
    )
    _add_check_run(
        db,
        case_id=case_id,
        owner_id=user.id,
        check_name="face_match",
        status="fail",
        score=0.11,
        threshold=0.2925,
        direction="higher_is_safer",
        reasons=["FACE_MISMATCH"],
        created_at=now - timedelta(minutes=2),
    )
    _add_check_run(
        db,
        case_id=case_id,
        owner_id=user.id,
        check_name="face_match",
        status="grey",
        score=0.24,
        threshold=0.2925,
        direction="higher_is_safer",
        reasons=["FACE_GREY"],
        created_at=now - timedelta(minutes=1),
    )
    ocr_run = _add_check_run(
        db,
        case_id=case_id,
        owner_id=user.id,
        check_name="ocr",
        status="pass",
        score=0.95,
        threshold=0.75,
        direction="higher_is_safer",
        reasons=[],
        created_at=now,
    )
    raw_id = "000099000123"
    cipher = FieldCipher(settings.IMAGE_STORE_KEY)
    for field_name, ocr_val, corrected_val in (
        ("id_number", raw_id, None),
        ("full_name", "NGUYEN VAN MAU", "NGUYỄN VĂN MẪU"),
        ("dob", "01/01/2000", None),
        ("place_of_residence", "Hà Nội", None),
    ):
        db.add(
            CardField(
                case_id=case_id,
                owner_id=user.id,
                capture_id=front_id,
                check_run_id=ocr_run.id,
                field=field_name,
                ocr_value=cipher.encrypt(
                    ocr_val, check_run_id=ocr_run.id, field=field_name, column="ocr"
                ),
                ocr_confidence=0.95,
                corrected_value=(
                    cipher.encrypt(
                        corrected_val,
                        check_run_id=ocr_run.id,
                        field=field_name,
                        column="corrected",
                    )
                    if corrected_val is not None
                    else None
                ),
            )
        )
    db.commit()

    assert (
        client.get(f"{API}/{case_id}", headers=normal_user_token_headers).status_code
        == 403
    )

    resp = client.get(f"{API}/{case_id}", headers=superuser_token_headers)
    assert resp.status_code == 200
    assert raw_id not in resp.text  # full ID number never leaves the backend
    page = resp.json()
    assert page["trace_id"] is None

    trace_id = uuid.uuid4().hex
    db.add(
        Trace(
            trace_id=trace_id,
            name="onboarding.run",
            subject_id=case_id,
            user_id=user.id,
            started_at=now,
            duration_ms=420.0,
            spans=3,
        )
    )
    db.commit()
    assert (
        client.get(f"{API}/{case_id}", headers=superuser_token_headers).json()[
            "trace_id"
        ]
        == trace_id
    )

    assert page["applicant"] == {
        "full_name": "Nguyễn Văn Mẫu",
        "email": user.email,
        "masked_id": "•••••••••123",
    }
    assert page["transactions"] == []

    checks = {c["check"]: c for c in page["checks"]}
    assert len(page["checks"]) == 2
    assert checks["face_match"] == {
        "check": "face_match",
        "status": "grey",
        "score": 0.24,
        "threshold": 0.2925,
        "grey_zone": [0.1928, 0.2925],
        "direction": "higher_is_safer",
        "reasons": ["FACE_GREY"],
    }
    assert checks["ocr"]["grey_zone"] == [0.6, 0.75]

    fields = {f["key"]: f for f in page["fields"]}
    assert fields["id_number"] == {
        "key": "id_number",
        "label": "Số CCCD",
        "read": "•••••••••123",
        "value": "•••••••••123",
    }
    assert fields["full_name"] == {
        "key": "full_name",
        "label": "Họ và tên",
        "read": "NGUYEN VAN MAU",
        "value": "NGUYỄN VĂN MẪU",
    }
    assert fields["place_of_residence"] == {
        "key": "place_of_residence",
        "label": "Nơi thường trú",
        "read": "Hà Nội",
        "value": "Hà Nội",
    }


def test_alert_case_page_lists_exact_transactions_and_forbids_applicants(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    h = superuser_token_headers
    _play_a_day(client, h)
    case_id = client.get(API, headers=h).json()[0]["case"]["case_id"]
    run = db.exec(select(BusinessClock).where(BusinessClock.is_current)).one()

    assert (
        client.get(f"{API}/{case_id}", headers=normal_user_token_headers).status_code
        == 403
    )

    page = client.get(f"{API}/{case_id}", headers=h).json()
    assert page["applicant"] is None
    assert page["checks"] == []
    assert page["fields"] == []
    assert isinstance(page["trace_id"], str) and len(page["trace_id"]) > 0
    assert datetime.fromisoformat(page["alert"]["window_start"]) == (
        datetime(2022, 9, 7, 0, 0, tzinfo=UTC) + timedelta(days=run.offset_days)
    )

    day_df = jobs._replayer().frames(REPLAY_DAYS[0]).set_index("txn_id")
    expected_ids = page["alert"]["transaction_ids"][:50]
    txns = page["transactions"]
    assert 0 < len(txns) <= 50
    assert [t["id"] for t in txns] == expected_ids
    for txn in txns:
        row = day_df.loc[txn["id"]]
        assert txn["from_account"] == str(row["from_account"])
        assert txn["to_account"] == str(row["to_account"])
        assert isinstance(txn["amount_usd"], str)
        expected_usd = to_usd(
            str(row["amount_paid"]), str(row["payment_currency"]).strip()
        )
        assert Decimal(txn["amount_usd"]) == expected_usd
        expected_at = datetime.fromisoformat(str(row["at"])).replace(
            tzinfo=UTC
        ) + timedelta(days=run.offset_days)
        assert datetime.fromisoformat(txn["at"]) == expected_at
        assert txn["format"] == str(row["payment_format"]).strip()
