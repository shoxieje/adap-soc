"""OCR fields on real Postgres: staged by #2, encrypted into `cardfield` when its run is recorded."""

import uuid
from datetime import date

from sqlmodel import Session, col, select

from app.check_runs import SqlCheckRunRecorder
from app.models import Capture as CaptureRow
from app.models import (
    CaptureKind,
    CardField,
    CheckRun,
    OnboardingSession,
    get_datetime_utc,
)
from app.onboarding_identity import SqlOnboardingIdentity
from ekyc.checks.base import check_result
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_check
from ekyc.timing import Timer
from tests.integration.utils.user import create_random_user

CFG = CheckThreshold(direction="higher_is_safer", threshold=0.75)
FIELDS = {
    "id_number": "000000000123",
    "full_name": "NGUYEN VAN MAU",
    "dob": "01/01/2000",
    "sex": "Nam",
    "expiry_date": "01/01/2040",
}


class _Check:
    """A check that only names itself: what the recorder sees of #2 or another check."""

    def __init__(self, name: str, number: int) -> None:
        self.name, self.number = name, number

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        return check_result(
            self.name,
            cfg,
            Timer(),
            status="pass",
            score=0.99,
            reasons=[],
            evidence={},
            model_version="test/v1",
        )


def _session(db: Session) -> tuple[OnboardingSession, str]:
    user = create_random_user(db)
    capture_id = uuid.uuid4().hex
    db.add(CaptureRow(id=capture_id, owner_id=user.id, kind=CaptureKind.card_front))
    current = OnboardingSession(
        case_id=uuid.uuid4().hex,
        owner_id=user.id,
        status="submitted",
        created_at=get_datetime_utc(),
        submitted_at=get_datetime_utc(),
        front_capture_id=capture_id,
    )
    db.add(current)
    db.flush()
    return current, capture_id


def _record(
    db: Session, identity: SqlOnboardingIdentity, check: _Check, key: str
) -> None:
    recorder = SqlCheckRunRecorder(
        db,
        owner_id=identity.current.owner_id,
        source="app",
        key=key,
        on_ocr_recorded=identity.persist_staged,
    )
    inp = CheckInput(subject_id=identity.current.case_id, as_of=date(2026, 11, 24))
    run_check(check, inp, CFG, recorder=recorder)


def test_staged_fields_land_encrypted_with_the_ocr_run_and_read_back(
    db: Session,
) -> None:
    key = "test-" + uuid.uuid4().hex
    current, capture_id = _session(db)
    try:
        identity = SqlOnboardingIdentity(db, current, key=key)
        identity.save(
            case_id=current.case_id,
            capture_id=capture_id,
            fields=FIELDS,
            confidences=dict.fromkeys(FIELDS, 0.98),
        )
        _record(db, identity, _Check("ocr", 2), key)

        rows = db.exec(
            select(CardField).where(CardField.case_id == current.case_id)
        ).all()
        assert {r.field for r in rows} == set(FIELDS)
        run = db.exec(select(CheckRun).where(CheckRun.case_id == current.case_id)).one()
        assert {r.check_run_id for r in rows} == {run.id}
        for r in rows:
            assert FIELDS[r.field].encode() not in r.ocr_value  # no plaintext at rest
        assert identity.read_fields() == FIELDS
    finally:
        db.rollback()


def test_a_second_ocr_run_wins_and_other_checks_write_no_fields(db: Session) -> None:
    key = "test-" + uuid.uuid4().hex
    current, capture_id = _session(db)
    try:
        identity = SqlOnboardingIdentity(db, current, key=key)
        identity.save(
            case_id=current.case_id,
            capture_id=capture_id,
            fields=FIELDS,
            confidences=dict.fromkeys(FIELDS, 0.7),
        )
        _record(db, identity, _Check("ocr", 2), key)
        reread = {**FIELDS, "full_name": "NGUYEN VAN MAU HAI"}
        identity.save(
            case_id=current.case_id,
            capture_id=capture_id,
            fields=reread,
            confidences=dict.fromkeys(reread, 0.99),
        )
        _record(db, identity, _Check("ocr", 2), key)
        _record(db, identity, _Check("forgery", 4), key)  # nothing staged is left

        assert identity.read_fields() == reread
        runs = db.exec(
            select(CardField.check_run_id)
            .where(CardField.case_id == current.case_id)
            .order_by(col(CardField.created_at))
        ).all()
        assert len(set(runs)) == 2  # one field set per OCR run, never an update
    finally:
        db.rollback()


def test_fields_for_another_case_are_not_staged(db: Session) -> None:
    key = "test-" + uuid.uuid4().hex
    current, capture_id = _session(db)
    try:
        identity = SqlOnboardingIdentity(db, current, key=key)
        identity.save(
            case_id="another-case",
            capture_id=capture_id,
            fields=FIELDS,
            confidences=dict.fromkeys(FIELDS, 0.98),
        )
        _record(db, identity, _Check("ocr", 2), key)

        assert (
            db.exec(select(CardField).where(CardField.case_id == current.case_id)).all()
            == []
        )
    finally:
        db.rollback()
