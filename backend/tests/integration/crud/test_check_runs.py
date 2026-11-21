"""The M1 tables on real Postgres: check runs round-trip, deletes cascade, face search by cosine."""

import uuid
from datetime import date

from sqlmodel import Session, col, select

from app.check_runs import SqlCheckRunRecorder
from app.models import FACE_EMBEDDING_DIM, CheckRun, FaceEmbedding
from ekyc.checks.base import StubCheck
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service import run_check
from tests.integration.utils.user import create_random_user

CFG = CheckThreshold(
    direction="higher_is_riskier",
    threshold=0.5,
    grey_zone=(0.5, 0.9),
    hard_threshold=0.9,
)


def _inp(case_id: str) -> CheckInput:
    return CheckInput(subject_id=case_id, as_of=date(2026, 11, 21))


def _unit(i: int) -> list[float]:
    v = [0.0] * FACE_EMBEDDING_DIM
    v[i] = 1.0
    return v


def test_a_recorded_run_reads_back_as_the_same_check_result(db: Session) -> None:
    user = create_random_user(db)
    case_id = f"case-{uuid.uuid4().hex[:8]}"
    rec = SqlCheckRunRecorder(db, owner_id=user.id, source="app", key="test-key")
    first = run_check(StubCheck("forgery", 4), _inp(case_id), CFG, recorder=rec)
    run_check(StubCheck("forgery", 4), _inp(case_id), CFG, recorder=rec)  # a re-run
    db.commit()
    rows = db.exec(
        select(CheckRun)
        .where(CheckRun.case_id == case_id)
        .order_by(col(CheckRun.created_at))
    ).all()
    assert len(rows) == 2  # a re-run is a new row, never an update
    assert rows[0].to_check_result() == first
    assert rows[0].hard_threshold == 0.9


def test_deleting_the_applicant_deletes_their_runs_and_embeddings(db: Session) -> None:
    user = create_random_user(db)
    case_id = f"case-{uuid.uuid4().hex[:8]}"
    run_check(
        StubCheck("face_match", 5), _inp(case_id), CFG,
        recorder=SqlCheckRunRecorder(db, owner_id=user.id, source="app", key="test-key"),
    )  # fmt: skip
    db.flush()
    run = db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).one()
    db.add(
        FaceEmbedding(
            case_id=case_id, owner_id=user.id, check_run_id=run.id, source="app",
            embedding=_unit(0), model_version="buffalo_l",
        )
    )  # fmt: skip
    db.commit()
    db.delete(user)
    db.commit()
    assert db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).all() == []
    assert (
        db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == case_id)).all()
        == []
    )


def test_the_nearest_face_is_found_by_cosine_within_one_source(db: Session) -> None:
    user = create_random_user(db)
    source = f"eval-{uuid.uuid4().hex[:8]}"
    case_id = f"case-{uuid.uuid4().hex[:8]}"
    run_check(
        StubCheck("face_match", 5), _inp(case_id), CFG,
        recorder=SqlCheckRunRecorder(db, owner_id=user.id, source=source, key="test-key"),
    )  # fmt: skip
    db.flush()
    run = db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).one()
    near = [0.9, 0.1] + [0.0] * (FACE_EMBEDDING_DIM - 2)
    for i, src in [(0, source), (1, source), (0, "app")]:
        db.add(
            FaceEmbedding(
                case_id=f"{case_id}-{i}-{src}", owner_id=user.id, check_run_id=run.id,
                source=src, embedding=_unit(i), model_version="buffalo_l",
            )
        )  # fmt: skip
    db.commit()
    distance = FaceEmbedding.__table__.c.embedding.cosine_distance(near)  # type: ignore[attr-defined]
    hits = db.exec(
        select(FaceEmbedding).where(FaceEmbedding.source == source).order_by(distance)
    ).all()
    assert [h.case_id for h in hits] == [
        f"{case_id}-0-{source}",
        f"{case_id}-1-{source}",
    ]
