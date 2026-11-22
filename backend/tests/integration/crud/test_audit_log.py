"""Postgres integration tests for `SqlAuditLog`, gapless rollbacks, tampering, PDPA
erasure, and the standalone `ekyc.audit.verify` CLI."""

import uuid
from collections.abc import Generator
from datetime import UTC, date, datetime
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlmodel import Session

from app.core.config import settings
from app.models import AuditEventRow, DecisionRow
from app.replay import advance_to, start_run
from app.stores.audit import SqlAuditLog
from app.stores.cases import SqlCaseStore, SqlDecisionStore
from ekyc.audit.log import ChainBreak, verify_chain
from ekyc.audit.verify import main as verify_cli_main
from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.prepare import DayFrames
from ekyc.service.monitoring import c1_thresholds
from ekyc.service.review import record_reviewer_decision
from tests.unit.test_aml_replay_window import FX, _model
from tests.unit.test_replay_cli import THRESHOLD, _csv


def _db_url() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


@pytest.fixture
def clean_audit(db: Session) -> Generator[SqlAuditLog]:
    db.rollback()
    db.connection().execute(text("TRUNCATE audit_event, audit_payload"))
    db.commit()
    yield SqlAuditLog(db)
    db.rollback()
    db.connection().execute(text("TRUNCATE audit_event, audit_payload"))
    db.commit()


def test_sql_audit_chain_rollback_gapless_erasure_and_tampering(
    db: Session, clean_audit: SqlAuditLog
) -> None:
    audit = clean_audit
    cases = SqlCaseStore(db)
    decisions = SqlDecisionStore(db)

    e0 = audit.append(actor="system:boot", event_type="boot", payload={"v": 1})
    db.commit()

    # Rolled-back write must leave no gap in `seq`.
    audit.append(actor="system:fail", event_type="fail", payload={"v": 999})
    db.rollback()

    cid = f"case-sql-aud-{uuid.uuid4().hex[:8]}"
    cases.open_for_applicant(
        case_id=cid,
        applicant_id="app-1",
        opened_at=datetime(2026, 11, 22, 8, 0, tzinfo=UTC),
    )
    _, _, did = record_reviewer_decision(
        case_id=cid,
        reviewer_id="rev-1",
        action="reject",
        reason_code="FRAUD_MATCH",
        cases=cases,
        decisions=decisions,
        audit=audit,
    )
    db.commit()

    events = audit.iter_events()
    assert [e.seq for e in events] == [0, 1]
    assert events[1].prev_hash == e0.hash
    decided = db.get(DecisionRow, did)
    assert decided is not None and decided.trace_id == events[1].trace_id is not None
    assert verify_cli_main(["--database-url", _db_url()]) == 0

    # PDPA erasure preserves hash chain integrity.
    assert audit.erase_payload(events[1].payload_ref) is True
    db.commit()
    assert audit.get_payload(events[1].payload_ref) is None
    assert did is not None
    assert verify_cli_main(["--database-url", _db_url()]) == 0

    # Direct SQL tampering is caught by both `verify_chain` and CLI exit 1.
    row = db.get(AuditEventRow, 1)
    assert row is not None
    row.actor = "attacker"
    db.add(row)
    db.commit()
    assert verify_chain(audit.iter_events()) == ChainBreak(1, "event hash mismatch")
    assert verify_cli_main(["--database-url", _db_url()]) == 1


def test_replay_advance_to_logs_audit_event_atomically(
    db: Session, clean_audit: SqlAuditLog, tmp_path: Path
) -> None:
    audit = clean_audit
    model, sha = _model(tmp_path / "weights", hot=True)
    frames = DayFrames(
        _csv(tmp_path / "data", days=(7,)) / "HI-Small_Trans.csv",
        cache_dir=None,
        split=False,
    )
    th = c1_thresholds(load_thresholds(), C1Config("aml-1/r01", sha, THRESHOLD))
    run = start_run(db, date(2026, 12, 23))
    db.commit()

    played = advance_to(
        db,
        run.run_id,
        date(2022, 9, 7),
        frames=frames,
        model=model,
        thresholds=th,
        fx=FX,
        model_sha256=sha,
    )
    events = audit.iter_events()
    assert len(events) == 1
    assert events[0].type == "replay.day_advanced"
    payload = audit.get_payload(events[0].payload_ref)
    assert payload is not None
    assert payload["run_id"] == run.run_id
    assert payload["alerts"] == played.alerts

    db.rollback()
    assert audit.iter_events() == []
