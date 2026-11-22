"""The M1 tables on real Postgres: check runs round-trip, deletes cascade, face search by cosine."""

import uuid
from datetime import date

import numpy as np
import pytest
from sqlmodel import Session, col, select

from app.check_runs import SqlCheckRunRecorder
from app.face_index import SqlFaceIndex
from app.models import FACE_EMBEDDING_DIM, CheckRun, FaceEmbedding
from ekyc.checks.base import StubCheck
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_check
from ekyc.storage.fields import id_number_hash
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
    SqlFaceIndex(db, owner_id=user.id, source="app", key="test-key").enrol(
        np.array(_unit(0)), model_version="buffalo_l", case_id=case_id,
        capture_id=uuid.uuid4().hex, id_number=None,
    )  # fmt: skip
    db.commit()
    db.delete(user)
    db.commit()
    assert db.exec(select(CheckRun).where(CheckRun.case_id == case_id)).all() == []
    assert (
        db.exec(select(FaceEmbedding).where(FaceEmbedding.case_id == case_id)).all()
        == []
    )


def _index(db: Session, source: str) -> SqlFaceIndex:
    return SqlFaceIndex(db, owner_id=None, source=source, key="test-key")


def test_the_nearest_face_is_found_by_cosine_within_one_source(db: Session) -> None:
    source = f"eval-{uuid.uuid4().hex[:8]}"
    for i, src in [(0, source), (1, source), (0, "app")]:
        _index(db, src).enrol(
            np.array(_unit(i)), model_version="buffalo_l", case_id=f"case-{i}-{src}",
            capture_id=uuid.uuid4().hex, id_number=None,
        )  # fmt: skip
    near = np.array([0.9, 0.1] + [0.0] * (FACE_EMBEDDING_DIM - 2))
    hit = _index(db, source).nearest(
        near, model_version="buffalo_l", exclude_case="x", id_number=None
    )
    assert hit is not None and hit.case_id == f"case-0-{source}"
    assert hit.cosine == pytest.approx(0.9 / np.linalg.norm([0.9, 0.1]))
    other_model = _index(db, source).nearest(
        near, model_version="other", exclude_case="x", id_number=None
    )
    assert other_model is None


def test_the_search_skips_the_own_case_and_the_same_id_number(db: Session) -> None:
    index = _index(db, f"eval-{uuid.uuid4().hex[:8]}")
    face = np.array(_unit(3))
    index.enrol(face, model_version="m", case_id="own", capture_id=uuid.uuid4().hex,
                id_number=None)  # fmt: skip
    index.enrol(face, model_version="m", case_id="returning", capture_id=uuid.uuid4().hex,
                id_number="001 234")  # fmt: skip
    assert (
        index.nearest(face, model_version="m", exclude_case="own", id_number="001234")
        is None
    )
    other = index.nearest(face, model_version="m", exclude_case="own", id_number="009")
    assert other is not None and other.case_id == "returning"


def test_enrolling_one_capture_again_keeps_one_row_with_the_corrected_id(
    db: Session,
) -> None:
    # a re-run after the applicant corrects a misread ID number (D-034)
    source = f"eval-{uuid.uuid4().hex[:8]}"
    capture = uuid.uuid4().hex
    for id_number in ("079200001234", "079200001284"):
        _index(db, source).enrol(
            np.array(_unit(5)), model_version="m", case_id="c", capture_id=capture,
            id_number=id_number,
        )  # fmt: skip
    db.commit()
    rows = db.exec(select(FaceEmbedding).where(FaceEmbedding.source == source)).all()
    assert len(rows) == 1
    assert rows[0].id_number_hash == id_number_hash("test-key", "079200001284")
