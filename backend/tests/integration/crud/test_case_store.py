"""Postgres SQL store contract suite, schema constraints, and replay case opening."""

import uuid
from collections.abc import Generator
from datetime import UTC, datetime
from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.models import AlertRow, BusinessClock, ReviewCase
from app.replay import advance_to, start_run
from app.stores.cases import SqlCaseStore, SqlDecisionStore, SqlInvestigationNoteStore
from ekyc.contracts.alert import Alert
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.prepare import DayFrames
from ekyc.service.monitoring import c1_thresholds
from tests.unit.test_aml_replay_window import FX, _model
from tests.unit.test_case_store_contract import (
    HitlStoresUnderTest,
    test_case_open_for_alert_is_idempotent_and_queues,
    test_claim_and_record_reviewer_decision_closes_case,
    test_investigation_notes_are_append_only_per_alert,
    test_missing_case_raises_case_not_found,
)
from tests.unit.test_replay_cli import THRESHOLD, _csv

__all__ = [
    "test_case_open_for_alert_is_idempotent_and_queues",
    "test_claim_and_record_reviewer_decision_closes_case",
    "test_investigation_notes_are_append_only_per_alert",
    "test_missing_case_raises_case_not_found",
]

DAY = datetime(2022, 9, 7, 0, 0)
END = datetime(2022, 9, 8, 0, 0)


def _seed_alert(session: Session, run_id: str, alert_id: str) -> None:
    alert = Alert(
        alert_id=alert_id,
        account_id="001/a",
        counterparty_account_ids=["002/b"],
        window_start=DAY,
        window_end=END,
        opened_at=END,
        transaction_ids=["0"],
        score=0.9,
        threshold=0.5,
        velocity_rule_hits=[],
    )
    session.add(AlertRow(run_id=run_id, **alert.model_dump(mode="python")))
    session.flush()


@pytest.fixture
def stores(db: Session) -> Generator[HitlStoresUnderTest]:
    yield HitlStoresUnderTest(
        cases=SqlCaseStore(db),
        decisions=SqlDecisionStore(db),
        notes=SqlInvestigationNoteStore(db),
        seed_alert=lambda run_id, alert_id: _seed_alert(db, run_id, alert_id),
    )
    db.rollback()


def test_review_case_kind_target_constraint_enforced_by_postgres(db: Session) -> None:
    bad = ReviewCase(
        case_id=f"bad-{uuid.uuid4().hex[:8]}",
        kind="onboarding",
        status="open",
        opened_at=datetime(2026, 11, 22, 10, 0, tzinfo=UTC),
        applicant_id=None,
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_review_case_alert_fk_refuses_unknown_alert(db: Session) -> None:
    bad = ReviewCase(
        case_id=f"bad-{uuid.uuid4().hex[:8]}",
        kind="transaction_alert",
        status="open",
        opened_at=datetime(2026, 11, 22, 10, 0, tzinfo=UTC),
        run_id="missing-run",
        alert_id="missing-alert",
    )
    db.add(bad)
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()


def test_advance_to_opens_review_cases_atomically_and_rolls_back(
    db: Session, tmp_path: Path
) -> None:
    model, sha = _model(tmp_path / "weights", hot=True)
    frames = DayFrames(
        _csv(tmp_path / "data", days=(7, 8)) / "HI-Small_Trans.csv",
        cache_dir=None,
        split=False,
    )
    th = c1_thresholds(load_thresholds(), C1Config("aml-1/r01", sha, THRESHOLD))

    run = start_run(db, datetime(2026, 12, 23, tzinfo=UTC).date())
    db.commit()

    played = advance_to(
        db,
        run.run_id,
        DAY.date(),
        frames=frames,
        model=model,
        thresholds=th,
        fx=FX,
        model_sha256=sha,
    )
    alerts = list(db.exec(select(AlertRow).where(AlertRow.run_id == run.run_id)).all())
    cases = list(
        db.exec(select(ReviewCase).where(ReviewCase.run_id == run.run_id)).all()
    )
    assert played.alerts > 0
    assert len(alerts) == len(cases) == played.alerts
    assert all(
        a.case_id is not None and a.model_sha256 == sha and a.trace_id for a in alerts
    )
    case_ids = {c.case_id for c in cases}
    assert {a.case_id for a in alerts} == case_ids

    db.rollback()
    assert (
        db.exec(select(ReviewCase).where(ReviewCase.run_id == run.run_id)).all() == []
    )
    clock = db.get(BusinessClock, run.run_id)
    assert clock is not None and clock.last_day is None
