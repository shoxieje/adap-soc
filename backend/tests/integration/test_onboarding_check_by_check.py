"""Check-by-check onboarding commits, resumability, and lock-free checks on real Postgres."""

import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import connect
from psycopg.rows import dict_row
from sqlmodel import Session, col, select

from app import onboarding as app_onboarding
from app.check_runs import CommittingCheckRunRecorder
from app.core.config import settings
from app.core.db import engine
from app.face_index import FACE_INDEX_LOCK, SqlFaceIndex
from app.live_review import CHANNEL
from app.models import (
    AuditEventRow,
    AuditPayloadRow,
    Capture,
    CaptureKind,
    CheckRun,
    DecisionRow,
    FaceEmbedding,
    OnboardingSession,
    get_datetime_utc,
)
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.checks.base import Check, check_result
from ekyc.checks.person.duplicate import face_index_in_scope
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service import onboarding as onboarding_service
from ekyc.timing import Timer
from tests.integration.utils.user import create_random_user


def _conninfo() -> str:
    return str(settings.DATABASE_URL).replace(
        "postgresql+psycopg://", "postgresql://", 1
    )


def _create_submitted_session(db: Session) -> str:
    user = create_random_user(db)
    front_id, back_id, live_id = uuid.uuid4().hex, uuid.uuid4().hex, uuid.uuid4().hex
    db.add(Capture(id=front_id, owner_id=user.id, kind=CaptureKind.card_front))
    db.add(Capture(id=back_id, owner_id=user.id, kind=CaptureKind.card_back))
    db.add(Capture(id=live_id, owner_id=user.id, kind=CaptureKind.liveness))
    case_id = f"case-{uuid.uuid4().hex[:12]}"
    db.add(
        OnboardingSession(
            case_id=case_id,
            owner_id=user.id,
            status=app_onboarding.SUBMITTED,
            submitted_at=get_datetime_utc(),
            front_capture_id=front_id,
            back_capture_id=back_id,
            liveness_capture_id=live_id,
        )
    )
    db.commit()
    return case_id


def _delete_checkpoint(case_id: str) -> None:
    with connect(
        _conninfo(), autocommit=True, prepare_threshold=0, row_factory=dict_row
    ) as conn:
        PostgresSaver(conn, serde=onboarding_checkpoint_serializer()).delete_thread(
            case_id
        )


class _StubCheck:
    def __init__(
        self,
        name: str,
        number: int,
        *,
        status: str = "pass",
        calls: list[str] | None = None,
        on_run: Callable[[str], None] | None = None,
    ) -> None:
        self.name = name
        self.number = number
        self._status = status
        self._calls = calls
        self._on_run = on_run

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        if self._calls is not None:
            self._calls.append(self.name)
        if self._on_run is not None:
            self._on_run(inp.subject_id)
        score = 0.95 if cfg.direction == "higher_is_safer" else 0.05
        if self._status == "grey" and cfg.grey_zone is not None:
            score = sum(cfg.grey_zone) / 2.0
        return check_result(
            self.name,
            cfg,
            Timer(),
            status=self._status,  # type: ignore[arg-type]
            score=score,
            reasons=[] if self._status == "pass" else ["STUB_GREY"],
            evidence={},
            model_version="stub-pg/v1",
        )


# The waves the checks run in (ekyc.service.onboarding's prerequisites)
FIRST_WAVE = {
    "capture_quality",
    "document_type",
    "quality_gate",
    "ocr",
    "forgery",
    "face_match",
    "liveness",
    "deepfake",
}
AFTER_OCR = {"cccd_rules", "blacklist", "duplicate_face"}


def _stub_checks(
    *,
    calls: list[str] | None = None,
    hooks: dict[str, Callable[[str], None]] | None = None,
    statuses: dict[str, str] | None = None,
) -> dict[str, Check]:
    return {
        name: _StubCheck(
            name,
            chk.number,
            status=(statuses or {}).get(name, "pass"),
            calls=calls,
            on_run=(hooks or {}).get(name),
        )
        for name, chk in ONBOARDING_CHECKS.items()
    }


def test_each_check_commits_and_notifies_before_later_waves_and_decision(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    case_id = _create_submitted_session(db)
    seen_mid_run: list[tuple[set[str], int]] = []

    def observe_in_second_wave(cid: str) -> None:
        with Session(engine) as other:
            committed_checks = {
                r.check_name
                for r in other.exec(
                    select(CheckRun).where(CheckRun.case_id == cid)
                ).all()
            }
            decisions = other.exec(
                select(DecisionRow).where(DecisionRow.case_id == cid)
            ).all()
            seen_mid_run.append((committed_checks, len(decisions)))

    monkeypatch.setattr(
        onboarding_service,
        "ONBOARDING_CHECKS",
        _stub_checks(hooks={"duplicate_face": observe_in_second_wave}),
    )

    try:
        with connect(_conninfo(), autocommit=True) as listener:
            listener.execute(f"LISTEN {CHANNEL}")
            app_onboarding.finish(case_id)
            notifies = [
                n.payload
                for n in listener.notifies(timeout=0.3)
                if n.payload == case_id
            ]

        assert len(seen_mid_run) == 1
        committed, decisions = seen_mid_run[0]
        # the whole first wave is committed; of the second, at most #9's siblings
        assert FIRST_WAVE <= committed <= FIRST_WAVE | AFTER_OCR - {"duplicate_face"}
        assert decisions == 0
        # 12 per-check commits + 1 final decision commit = 13 distinct notifications.
        assert len(notifies) == 13
    finally:
        _delete_checkpoint(case_id)


def test_retry_after_a_failure_in_the_first_wave_writes_each_check_once_and_matches_clean_run(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    clean_case = _create_submitted_session(db)
    retry_case = _create_submitted_session(db)
    statuses = {"face_match": "grey"}

    try:
        monkeypatch.setattr(
            onboarding_service, "ONBOARDING_CHECKS", _stub_checks(statuses=statuses)
        )
        app_onboarding.finish(clean_case)
        with Session(engine) as s:
            clean_decision = s.exec(
                select(DecisionRow).where(DecisionRow.case_id == clean_case)
            ).one()
            clean_expected = (
                clean_decision.outcome,
                clean_decision.flags,
                clean_decision.rule_trace,
            )

        calls: list[str] = []
        monkeypatch.setattr(
            onboarding_service,
            "ONBOARDING_CHECKS",
            _stub_checks(calls=calls, statuses=statuses),
        )
        real_record = CommittingCheckRunRecorder.record
        should_fail = True

        def fail_on_face_match(
            self: CommittingCheckRunRecorder,
            inp: CheckInput,
            cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> CheckResult | None:
            if should_fail and result.check == "face_match":
                raise RuntimeError("simulated worker failure on face_match")
            return real_record(self, inp, cfg, result, trace_id=trace_id)

        monkeypatch.setattr(CommittingCheckRunRecorder, "record", fail_on_face_match)

        with pytest.raises(
            RuntimeError, match="simulated worker failure on face_match"
        ):
            app_onboarding.finish(retry_case)

        with Session(engine) as s:
            partial = s.exec(
                select(CheckRun).where(CheckRun.case_id == retry_case)
            ).all()
            # face_match's siblings may have committed; nothing after the first wave has
            assert {r.check_name for r in partial} <= FIRST_WAVE - {"face_match"}
            assert (
                s.exec(
                    select(DecisionRow).where(DecisionRow.case_id == retry_case)
                ).first()
                is None
            )
            row = s.get(OnboardingSession, retry_case)
            assert row is not None and row.status == app_onboarding.SUBMITTED

        should_fail = False
        calls.clear()
        app_onboarding.finish(retry_case)

        # the retry runs face_match, any sibling whose checkpoint write was lost, and the
        # later waves; a check already committed keeps its one row
        assert "face_match" in calls and AFTER_OCR <= set(calls)
        assert set(calls) <= FIRST_WAVE | AFTER_OCR
        with Session(engine) as s:
            all_runs = s.exec(
                select(CheckRun).where(CheckRun.case_id == retry_case)
            ).all()
            assert len(all_runs) == 12
            assert {r.check_name for r in all_runs} == set(ONBOARDING_CHECKS) | {
                "attempt_pattern"
            }
            retried_decision = s.exec(
                select(DecisionRow).where(DecisionRow.case_id == retry_case)
            ).one()
            assert (
                retried_decision.outcome,
                retried_decision.flags,
                retried_decision.rule_trace,
            ) == clean_expected
            explanation = app_onboarding.pending_review_explanation(s, retry_case)
            assert explanation is not None and len(explanation.results) == 12
    finally:
        _delete_checkpoint(clean_case)
        _delete_checkpoint(retry_case)


def test_a_retry_that_lost_its_checkpoint_writes_no_check_twice(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker died after some checks committed and before LangGraph saved them: the retry
    runs every check again, and each keeps its one committed row."""
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    clean_case = _create_submitted_session(db)
    retry_case = _create_submitted_session(db)
    try:
        monkeypatch.setattr(onboarding_service, "ONBOARDING_CHECKS", _stub_checks())
        app_onboarding.finish(clean_case)
        with Session(engine) as s:
            clean = s.exec(
                select(DecisionRow).where(DecisionRow.case_id == clean_case)
            ).one()

        real_record = CommittingCheckRunRecorder.record

        def die_after_the_first_wave(
            self: CommittingCheckRunRecorder,
            inp: CheckInput,
            cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> CheckResult | None:
            if result.check in AFTER_OCR:
                raise RuntimeError("worker killed")
            return real_record(self, inp, cfg, result, trace_id=trace_id)

        monkeypatch.setattr(
            CommittingCheckRunRecorder, "record", die_after_the_first_wave
        )
        with pytest.raises(RuntimeError, match="worker killed"):
            app_onboarding.finish(retry_case)
        with Session(engine) as s:
            committed = s.exec(
                select(CheckRun).where(CheckRun.case_id == retry_case)
            ).all()
            assert {r.check_name for r in committed} == FIRST_WAVE

        _delete_checkpoint(retry_case)  # nothing LangGraph saved survives
        monkeypatch.setattr(CommittingCheckRunRecorder, "record", real_record)
        calls: list[str] = []
        monkeypatch.setattr(
            onboarding_service, "ONBOARDING_CHECKS", _stub_checks(calls=calls)
        )
        app_onboarding.finish(retry_case)

        assert FIRST_WAVE <= set(calls)  # run again, recorded once
        with Session(engine) as s:
            runs = s.exec(select(CheckRun).where(CheckRun.case_id == retry_case)).all()
            assert len(runs) == 12
            assert {r.check_name for r in runs} == set(ONBOARDING_CHECKS) | {
                "attempt_pattern"
            }
            retried = s.exec(
                select(DecisionRow).where(DecisionRow.case_id == retry_case)
            ).one()
            assert (retried.outcome, retried.flags, retried.rule_trace) == (
                clean.outcome,
                clean.flags,
                clean.rule_trace,
            )
    finally:
        _delete_checkpoint(clean_case)
        _delete_checkpoint(retry_case)


def test_no_session_row_lock_is_held_while_checks_run(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    case_id = _create_submitted_session(db)
    locked_ok = False

    def try_nowait_lock(cid: str) -> None:
        nonlocal locked_ok
        with Session(engine) as other:
            row = other.exec(
                select(OnboardingSession)
                .where(OnboardingSession.case_id == cid)
                .with_for_update(nowait=True)
            ).one()
            assert row.case_id == cid
            locked_ok = True

    monkeypatch.setattr(
        onboarding_service,
        "ONBOARDING_CHECKS",
        _stub_checks(hooks={"quality_gate": try_nowait_lock}),
    )

    try:
        app_onboarding.finish(case_id)
        assert locked_ok is True
    finally:
        _delete_checkpoint(case_id)


def test_two_concurrent_runners_of_the_same_case_end_with_one_decision(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    case_id = _create_submitted_session(db)
    barrier = threading.Barrier(2, timeout=5.0)

    def wait_for_peer(_cid: str) -> None:
        barrier.wait()

    monkeypatch.setattr(
        onboarding_service,
        "ONBOARDING_CHECKS",
        _stub_checks(hooks={"quality_gate": wait_for_peer}),
    )

    errors: list[BaseException] = []

    def run_worker() -> None:
        try:
            app_onboarding.finish(case_id)
        except BaseException as exc:
            errors.append(exc)

    try:
        t1 = threading.Thread(target=run_worker)
        t2 = threading.Thread(target=run_worker)
        t1.start()
        t2.start()
        t1.join(timeout=15.0)
        t2.join(timeout=15.0)
        assert not t1.is_alive() and not t2.is_alive()
        assert not errors, errors

        with Session(engine) as s:
            decisions = s.exec(
                select(DecisionRow).where(DecisionRow.case_id == case_id)
            ).all()
            assert len(decisions) == 1
            audits = [
                ev
                for ev, payload in s.exec(
                    select(AuditEventRow, AuditPayloadRow)
                    .join(
                        AuditPayloadRow,
                        col(AuditPayloadRow.payload_ref)
                        == col(AuditEventRow.payload_ref),
                    )
                    .where(AuditEventRow.type == "onboarding.decided")
                ).all()
                if payload.payload and payload.payload.get("case_id") == case_id
            ]
            assert len(audits) == 1
    finally:
        _delete_checkpoint(case_id)


class _SameFaceDuplicateCheck:
    """#9 against the run's real face index (`app.face_index.LockedFaceIndex`), with one fixed
    face for every case; `found` gets the neighbour each case saw, `lock_free_after` whether
    the face-index lock was free right after the call returned or raised."""

    name = "duplicate_face"
    number = 9

    def __init__(
        self,
        model_version: str,
        found: dict[str, str | None],
        *,
        barrier: threading.Barrier | None = None,
        lock_free_after: dict[str, bool] | None = None,
    ) -> None:
        self._model = model_version
        self._found = found
        self._barrier = barrier
        self._lock_free_after = lock_free_after

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        index = face_index_in_scope()
        assert index is not None
        if self._barrier is not None:
            self._barrier.wait()
        try:
            near = index.search_and_enrol(
                np.ones(512) / np.sqrt(512),
                model_version=self._model,
                case_id=inp.subject_id,
                capture_id=f"cap-{inp.subject_id}",
                id_number=None,
            )
        finally:
            if self._lock_free_after is not None:
                self._lock_free_after[inp.subject_id] = _face_index_lock_is_free()
        self._found[inp.subject_id] = None if near is None else near.case_id
        return check_result(
            self.name,
            cfg,
            Timer(),
            status="pass",
            score=0.0 if near is None else max(0.0, near.cosine),
            reasons=[],
            evidence={},
            model_version=self._model,
        )


def _face_index_lock_is_free() -> bool:
    with connect(_conninfo(), autocommit=True) as probe:
        row = probe.execute(
            "SELECT pg_try_advisory_lock(%s)", (FACE_INDEX_LOCK,)
        ).fetchone()
        assert row is not None
        if row[0]:
            probe.execute("SELECT pg_advisory_unlock(%s)", (FACE_INDEX_LOCK,))
        return bool(row[0])


def _slow_enrol(monkeypatch: pytest.MonkeyPatch) -> None:
    """Widen the window between a search and its enrolment, inside the locked transaction:
    without the lock, two cases both search inside it."""
    real = SqlFaceIndex.enrol

    def slow(self: SqlFaceIndex, *args: Any, **kwargs: Any) -> None:
        time.sleep(0.3)
        real(self, *args, **kwargs)

    monkeypatch.setattr(SqlFaceIndex, "enrol", slow)


def _run_concurrently(*case_ids: str) -> None:
    errors: list[BaseException] = []

    def run(cid: str) -> None:
        try:
            app_onboarding.finish(cid)
        except BaseException as exc:
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(cid,)) for cid in case_ids]
    for t in threads:
        t.start()
    deadline = time.monotonic() + 30.0
    for t in threads:
        t.join(timeout=max(0.0, deadline - time.monotonic()))
    assert not any(t.is_alive() for t in threads), "a runner is still running"
    assert not errors, errors


def _duplicate_runs(*case_ids: str) -> dict[str, tuple[str, list[str]]]:
    with Session(engine) as s:
        return {
            r.case_id: (r.status, list(r.reasons))
            for r in s.exec(
                select(CheckRun).where(
                    col(CheckRun.case_id).in_(case_ids),
                    CheckRun.check_name == "duplicate_face",
                )
            ).all()
        }


def _clear_faces(model_version: str) -> None:
    with Session(engine) as s:
        for row in s.exec(
            select(FaceEmbedding).where(FaceEmbedding.model_version == model_version)
        ).all():
            s.delete(row)
        s.commit()


def test_two_workers_checking_the_same_face_at_once_find_each_other(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    model = f"stub-face/{uuid.uuid4().hex[:8]}"
    first, second = _create_submitted_session(db), _create_submitted_session(db)
    found: dict[str, str | None] = {}
    check = _SameFaceDuplicateCheck(
        model, found, barrier=threading.Barrier(2, timeout=10.0)
    )
    monkeypatch.setattr(
        onboarding_service,
        "ONBOARDING_CHECKS",
        _stub_checks() | {"duplicate_face": check},
    )
    _slow_enrol(monkeypatch)
    try:
        _run_concurrently(first, second)
        # #9 ran on both, or the run reports why not
        assert set(found) == {first, second}, _duplicate_runs(first, second)
        # one searched first and found nobody; the other waited for its enrolment and
        # found it
        assert sorted(v is None for v in found.values()) == [False, True], found
        assert found[first] in (None, second) and found[second] in (None, first)
    finally:
        _clear_faces(model)
        _delete_checkpoint(first)
        _delete_checkpoint(second)


def test_a_duplicate_check_that_fails_inside_the_index_releases_the_lock_at_once(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "LLM_PROVIDER", "disabled")
    model = f"stub-face/{uuid.uuid4().hex[:8]}"
    case_id = _create_submitted_session(db)
    found: dict[str, str | None] = {}
    lock_free_after: dict[str, bool] = {}
    monkeypatch.setattr(
        onboarding_service,
        "ONBOARDING_CHECKS",
        _stub_checks()
        | {
            "duplicate_face": _SameFaceDuplicateCheck(
                model, found, lock_free_after=lock_free_after
            )
        },
    )

    def enrol_fails(*_args: Any, **_kwargs: Any) -> None:
        raise RuntimeError("database gone between search and enrolment")

    monkeypatch.setattr(SqlFaceIndex, "enrol", enrol_fails)
    try:
        app_onboarding.finish(case_id)  # #9 -> CHECK_CRASHED; the case still decides
        assert lock_free_after == {case_id: True}  # free before #10 and the planner
        assert found == {}
        status, reasons = _duplicate_runs(case_id)[case_id]
        assert status == "error" and "CHECK_CRASHED" in reasons
        with Session(engine) as s:
            assert (
                s.exec(
                    select(FaceEmbedding).where(FaceEmbedding.model_version == model)
                ).first()
                is None
            )
    finally:
        _clear_faces(model)
        _delete_checkpoint(case_id)
