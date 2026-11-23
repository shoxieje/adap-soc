"""Session history counts one keyed identity across applicant accounts."""

from datetime import timedelta
from uuid import uuid4

from sqlmodel import Session

from app.models import OnboardingSession, get_datetime_utc
from app.onboarding_identity import SqlOnboardingIdentity
from ekyc.storage.fields import id_number_hash
from tests.integration.utils.user import create_random_user


def test_id_history_counts_current_and_recent_same_id_sessions_once(
    db: Session,
) -> None:
    first, second = create_random_user(db), create_random_user(db)
    synthetic_id = "000000000001"
    key = "test-" + uuid4().hex
    digest = id_number_hash(key, synthetic_id)
    now = get_datetime_utc()
    for age, prior_digest in (
        (timedelta(hours=1), digest),
        (timedelta(hours=25), digest),
        (timedelta(hours=1), id_number_hash(key, "000000000002")),
    ):
        db.add(
            OnboardingSession(
                case_id=uuid4().hex,
                owner_id=first.id,
                status="in_review",
                created_at=now - age,
                id_number_hash=prior_digest,
            )
        )
    current = OnboardingSession(
        case_id=uuid4().hex, owner_id=second.id, status="submitted"
    )
    db.add(current)
    db.flush()
    try:
        storage = SqlOnboardingIdentity(db, current, key=key)
        assert storage.count_attempts("0000 0000 0001") == 2
        assert storage.count_attempts(synthetic_id) == 2
        db.refresh(current)
        assert current.id_number_hash == digest
        assert current.id_number_hash != synthetic_id
    finally:
        db.rollback()
