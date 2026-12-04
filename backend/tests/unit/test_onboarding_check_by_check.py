"""Unit tests for check-by-check commits, checkpointer resumption, and unlocked check execution."""

import uuid
from contextlib import AbstractContextManager, nullcontext
from datetime import UTC, date, datetime
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from app import onboarding as app_onboarding
from app.check_runs import CommittingCheckRunRecorder
from app.models import CheckRun, OnboardingSession
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.checks.base import Check, check_result
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service import onboarding as onboarding_service
from ekyc.timing import Timer

AS_OF = date(2026, 11, 21)


class _CountingCheck:
    def __init__(self, name: str, number: int, calls: list[str]) -> None:
        self.name = name
        self.number = number
        self._calls = calls

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        _ = inp
        self._calls.append(self.name)
        return check_result(
            self.name,
            cfg,
            Timer(),
            status="pass",
            score=0.95 if cfg.direction == "higher_is_safer" else 0.05,
            reasons=[],
            evidence={},
            model_version="stub-pass/v1",
        )


def _counting_checks(calls: list[str]) -> dict[str, Check]:
    return {
        name: _CountingCheck(name, chk.number, calls)
        for name, chk in ONBOARDING_CHECKS.items()
    }


def test_retry_after_check_5_failure_runs_only_remaining_checks_and_matches_clean_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clean_calls: list[str] = []
    monkeypatch.setattr(
        onboarding_service, "ONBOARDING_CHECKS", _counting_checks(clean_calls)
    )
    clean_decision = onboarding_service.run_onboarding(
        "case-clean",
        as_of=AS_OF,
        card_retakes=0,
        read_card_fields=lambda: {"id_number": "079200001234"},
        count_attempts=lambda _id: 1,
    )
    assert isinstance(clean_decision, Decision) and clean_decision.outcome == "GREEN"

    retry_calls: list[str] = []
    monkeypatch.setattr(
        onboarding_service, "ONBOARDING_CHECKS", _counting_checks(retry_calls)
    )
    saver = InMemorySaver(serde=onboarding_checkpoint_serializer())
    recorded: list[str] = []
    fail_on_sixth = True

    class _FlakyRecorder:
        def record(
            self,
            inp: CheckInput,
            cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> None:
            _ = (inp, cfg, trace_id)
            if fail_on_sixth and len(recorded) == 5:
                raise RuntimeError("transient db error on check 6")
            recorded.append(result.check)

    rec = _FlakyRecorder()
    with pytest.raises(RuntimeError, match="transient db error on check 6"):
        onboarding_service.run_onboarding(
            "case-retry",
            as_of=AS_OF,
            card_retakes=0,
            recorder=rec,
            read_card_fields=lambda: {"id_number": "079200001234"},
            count_attempts=lambda _id: 1,
            checkpointer=saver,
        )

    assert len(recorded) == 5
    first_five = set(recorded)

    fail_on_sixth = False
    retry_calls.clear()
    resumed = onboarding_service.run_onboarding(
        "case-retry",
        as_of=AS_OF,
        card_retakes=0,
        recorder=rec,
        read_card_fields=lambda: {"id_number": "079200001234"},
        count_attempts=lambda _id: 1,
        checkpointer=saver,
    )

    assert isinstance(resumed, Decision)
    assert resumed.outcome == clean_decision.outcome
    assert resumed.flags == clean_decision.flags
    assert resumed.rule_trace == clean_decision.rule_trace
    assert len(recorded) == 12
    assert set(retry_calls).isdisjoint(first_five)
    assert len(retry_calls) == 6


def test_the_run_goes_on_with_the_result_the_recorder_holds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A retried job re-ran liveness, which passes now; the committed row says error. The
    decision follows the row."""
    monkeypatch.setattr(onboarding_service, "ONBOARDING_CHECKS", _counting_checks([]))

    class _HoldsLivenessError:
        def record(
            self,
            inp: CheckInput,
            cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> CheckResult | None:
            _ = (inp, trace_id)
            if result.check != "liveness":
                return None
            return result.model_copy(
                update={"status": "error", "score": None, "reasons": ["CHECK_CRASHED"]}
            )

    decision = onboarding_service.run_onboarding(
        "case-held",
        as_of=AS_OF,
        card_retakes=0,
        recorder=_HoldsLivenessError(),
        read_card_fields=lambda: {"id_number": "079200001234"},
        count_attempts=lambda _id: 1,
    )
    assert isinstance(decision, Decision) and decision.outcome != "GREEN"


def test_completed_checkpoint_starts_fresh_on_retake(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        onboarding_service, "ONBOARDING_CHECKS", _counting_checks(calls)
    )
    saver = InMemorySaver(serde=onboarding_checkpoint_serializer())

    first = onboarding_service.run_onboarding(
        "case-retake",
        as_of=AS_OF,
        card_retakes=0,
        read_card_fields=lambda: {"id_number": "079200001234"},
        count_attempts=lambda _id: 1,
        checkpointer=saver,
    )
    assert isinstance(first, Decision) and len(calls) == 11

    calls.clear()
    second = onboarding_service.run_onboarding(
        "case-retake",
        as_of=AS_OF,
        card_retakes=1,
        read_card_fields=lambda: {"id_number": "079200001234"},
        count_attempts=lambda _id: 1,
        checkpointer=saver,
    )
    assert isinstance(second, Decision) and len(calls) == 11


def test_committing_recorder_commits_each_check_in_its_own_short_session(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[str] = []

    class _FakeSession:
        def __init__(self, idx: int) -> None:
            self.idx = idx

        def __enter__(self) -> _FakeSession:
            events.append(f"open:{self.idx}")
            return self

        def __exit__(self, *_exc: object) -> None:
            events.append(f"close:{self.idx}")

        def get(self, _model: object, _id: object) -> None:
            return None  # nothing committed yet

        def add(self, row: object) -> None:
            assert isinstance(row, CheckRun)
            events.append(f"add:{self.idx}:{row.check_name}")

        def flush(self) -> None:
            events.append(f"flush:{self.idx}")

        def commit(self) -> None:
            events.append(f"commit:{self.idx}")

    created = 0

    def factory() -> Any:
        nonlocal created
        created += 1
        return _FakeSession(created)

    monkeypatch.setattr(
        "app.check_runs.notify_case",
        lambda s, cid: events.append(f"notify:{s.idx}:{cid}"),
    )

    def on_recorded(s: Any, r: CheckRun) -> None:
        events.append(f"hook:{s.idx}:{r.check_name}")

    rec = CommittingCheckRunRecorder(
        factory,
        run_key="case-1/0",
        owner_id=uuid.uuid4(),
        source="app",
        key="k",
        on_recorded=on_recorded,
    )
    cfg = CheckThreshold(direction="higher_is_safer", threshold=0.5)
    for name in ("quality_gate", "ocr"):
        inp = CheckInput(subject_id="case-1", as_of=AS_OF)
        res = check_result(
            name,
            cfg,
            Timer(),
            status="pass",
            score=0.9,
            reasons=[],
            evidence={},
            model_version="v1",
        )
        rec.record(inp, cfg, res, trace_id="trace-1")

    assert events == [
        "open:1",
        "add:1:quality_gate",
        "flush:1",
        "hook:1:quality_gate",
        "notify:1:case-1",
        "commit:1",
        "close:1",
        "open:2",
        "add:2:ocr",
        "flush:2",
        "hook:2:ocr",
        "notify:2:case-1",
        "commit:2",
        "close:2",
    ]


def test_a_check_run_again_in_the_same_run_keeps_the_committed_row_and_its_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg = CheckThreshold(direction="higher_is_safer", threshold=0.5)
    inp = CheckInput(subject_id="case-1", as_of=AS_OF)

    def result(status: str) -> CheckResult:
        return check_result(
            "liveness",
            cfg,
            Timer(),
            status=status,  # type: ignore[arg-type]
            score=0.9 if status == "pass" else None,
            reasons=[] if status == "pass" else ["TRITON_UNAVAILABLE"],
            evidence={},
            model_version="v1",
        )

    rows: dict[uuid.UUID, CheckRun] = {}
    hooks: list[str] = []

    class _Session:
        def __enter__(self) -> _Session:
            return self

        def __exit__(self, *_exc: object) -> None:
            pass

        def get(self, _model: object, row_id: uuid.UUID) -> CheckRun | None:
            return rows.get(row_id)

        def add(self, row: CheckRun) -> None:
            rows[row.id] = row

        def flush(self) -> None:
            pass

        def commit(self) -> None:
            pass

    def session() -> Any:
        return _Session()

    def recorder(run_key: str) -> CommittingCheckRunRecorder:
        return CommittingCheckRunRecorder(
            session,
            run_key=run_key,
            owner_id=None,
            source="app",
            key="k",
            on_recorded=lambda _s, r: hooks.append(r.check_name),
        )

    monkeypatch.setattr("app.check_runs.notify_case", lambda *_a: None)
    first = recorder("case-1/0").record(inp, cfg, result("error"), trace_id="t1")
    # the retried job: the same check, now passing, in the same run
    again = recorder("case-1/0").record(inp, cfg, result("pass"), trace_id="t2")
    # a retake is a new run: a new row
    retake = recorder("case-1/1").record(inp, cfg, result("pass"), trace_id="t3")

    assert first is None and retake is None
    assert again is not None and again.status == "error"
    assert again.reasons == ["TRITON_UNAVAILABLE"]
    assert len(rows) == 2 and hooks == ["liveness", "liveness"]


def test_finish_holds_no_session_open_during_checks_and_skips_when_already_decided(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    open_sessions = 0
    for_update_flags: list[bool] = []
    decisions_written: list[str] = []
    session_row = OnboardingSession(
        case_id="case-race",
        owner_id=uuid.uuid4(),
        status=app_onboarding.SUBMITTED,
        front_capture_id="f1",
        back_capture_id="b1",
        liveness_capture_id="l1",
        submitted_at=datetime.now(UTC),
    )

    class _FakeSession:
        def __enter__(self) -> _FakeSession:
            nonlocal open_sessions
            open_sessions += 1
            return self

        def __exit__(self, *_exc: object) -> None:
            nonlocal open_sessions
            open_sessions -= 1

        def exec(self, stmt: Any) -> Any:
            for_update_flags.append(stmt._for_update_arg is not None)

            class _One:
                def one(self) -> OnboardingSession:
                    return session_row.model_copy()

            return _One()

        def get(self, _model: Any, _pk: Any) -> None:
            return None

        def expunge(self, _obj: Any) -> None:
            return None

        def add(self, _obj: Any) -> None:
            return None

        def flush(self) -> None:
            return None

        def commit(self) -> None:
            return None

    class _FakeDecisionStore:
        def __init__(self, _session: Any) -> None:
            pass

        def record(self, decision: Decision, *, trace_id: str | None = None) -> str:
            _ = trace_id
            decisions_written.append(decision.case_id)
            return "dec-1"

    def fake_run_onboarding(case_id: str, **_kw: Any) -> Decision:
        # No DB session or row lock may be open while checks / planner run.
        assert open_sessions == 0
        # Simulate another worker finishing the case before we reach the final lock.
        session_row.status = app_onboarding.APPROVED
        return Decision(
            case_id=case_id,
            outcome="GREEN",
            decided_by="policy",
            rule_trace=[],
            flags=[],
            policy_version="test",
        )

    class _FakeConn:
        @classmethod
        def __class_getitem__(cls, _item: Any) -> type[_FakeConn]:
            return cls

        @staticmethod
        def connect(*_args: Any, **_kwargs: Any) -> AbstractContextManager[None]:
            return nullcontext(None)

    monkeypatch.setattr(app_onboarding, "_open_session", lambda: _FakeSession())
    monkeypatch.setattr(app_onboarding, "Connection", _FakeConn)
    monkeypatch.setattr(app_onboarding, "PostgresSaver", lambda *_a, **_kw: None)
    monkeypatch.setattr(app_onboarding, "run_onboarding", fake_run_onboarding)
    monkeypatch.setattr(app_onboarding, "SqlDecisionStore", _FakeDecisionStore)

    result = app_onboarding.finish("case-race")
    assert result.status == app_onboarding.APPROVED
    assert for_update_flags == [False, True]
    assert decisions_written == []
    assert open_sessions == 0
