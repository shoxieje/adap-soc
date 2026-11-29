"""Unit tests for app.traces: trace_rows aggregation, attrs filtering, cost rule, and write safety."""

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from app.traces import record_trace, trace_rows
from ekyc.observe import SpanRecord, observe

T0 = datetime(2026, 11, 25, 8, 0, 0, tzinfo=UTC)
TRACE_ID = "a" * 32


def _rec(
    span_id: str,
    name: str,
    *,
    parent_id: str | None = None,
    offset_ms: float = 0.0,
    duration_ms: float = 10.0,
    status: str = "ok",
    fields: dict[str, Any] | None = None,
) -> SpanRecord:
    return SpanRecord(
        trace_id=TRACE_ID,
        span_id=span_id,
        parent_id=parent_id,
        name=name,
        started_at=T0 + timedelta(milliseconds=offset_ms),
        duration_ms=duration_ms,
        status=status,
        fields=fields or {},
    )


def test_trace_rows_computes_offsets_kinds_totals_and_filters_attrs() -> None:
    user_id = uuid.uuid4()
    records = [
        _rec("root000000000001", "onboarding.run", duration_ms=500.0),
        _rec(
            "step000000000002",
            "planner.step",
            parent_id="root000000000001",
            offset_ms=10.0,
            duration_ms=120.0,
            fields={"outcome": "llm"},
        ),
        _rec(
            "llm0000000000003",
            "llm.call",
            parent_id="step000000000002",
            offset_ms=15.0,
            duration_ms=110.0,
            fields={
                "prompt_id": "planner_system/v1",
                "gen_ai.request.model": "gemini-3.1-flash-lite",
                "gen_ai.usage.input_tokens": 1000,
                "gen_ai.usage.output_tokens": 200,
                "cost_usd": 0.00055,
                "nested": {"drop": 1},
                "items": [1, 2],
                "empty": None,
                "ok": True,
            },
        ),
        _rec(
            "chk0000000000004",
            "check.run",
            parent_id="root000000000001",
            offset_ms=140.0,
            duration_ms=80.0,
            status="flag",
            fields={
                "check": "ocr",
                "status": "grey",
                "score": 0.62,
                "timings_ms": {"load": 5},
            },
        ),
        _rec(
            "tool000000000005",
            "tool.call",
            parent_id="root000000000001",
            offset_ms=230.0,
            duration_ms=25.0,
            fields={"tool": "account_summary", "rows": 4},
        ),
    ]

    trace, spans = trace_rows(
        records,
        name="onboarding.run",
        subject_id="case-1",
        user_id=user_id,
        outcome="AMBER",
    )

    assert trace.trace_id == TRACE_ID
    assert trace.name == "onboarding.run"
    assert trace.subject_id == "case-1"
    assert trace.user_id == user_id
    assert trace.started_at == T0
    assert trace.duration_ms == 500.0
    assert trace.llm_ms == pytest.approx(110.0)
    assert trace.tool_ms == pytest.approx(105.0)
    assert trace.outcome == "AMBER"
    assert trace.spans == 5
    assert trace.tokens_in == 1000
    assert trace.tokens_out == 200
    assert trace.cost_usd == pytest.approx(0.00055)

    by_id = {s.id: s for s in spans}
    assert [(s.id, s.kind, s.start_ms) for s in spans] == [
        ("root000000000001", "step", 0.0),
        ("step000000000002", "step", 10.0),
        ("llm0000000000003", "llm", 15.0),
        ("chk0000000000004", "check", 140.0),
        ("tool000000000005", "tool", 230.0),
    ]
    llm_span = by_id["llm0000000000003"]
    assert llm_span.model == "gemini-3.1-flash-lite"
    assert (llm_span.tokens_in, llm_span.tokens_out) == (1000, 200)
    assert llm_span.cost_usd == pytest.approx(0.00055)
    assert llm_span.attrs == {"prompt_id": "planner_system/v1", "ok": True}
    assert by_id["chk0000000000004"].attrs == {
        "check": "ocr",
        "status": "grey",
        "score": 0.62,
    }


def test_trace_sums_priced_cost_and_counts_unpriced_calls() -> None:
    records = [
        _rec("root000000000001", "onboarding.run", duration_ms=100.0),
        _rec(
            "llm0000000000002",
            "llm.call",
            parent_id="root000000000001",
            fields={
                "gen_ai.request.model": "gemini-3.1-flash-lite",
                "gen_ai.usage.input_tokens": 100,
                "gen_ai.usage.output_tokens": 50,
                "cost_usd": 0.0001,
            },
        ),
        _rec(
            "llm0000000000003",
            "llm.call",
            parent_id="root000000000001",
            fields={
                "gen_ai.request.model": "unpriced-model",
                "gen_ai.usage.input_tokens": 10,
                "gen_ai.usage.output_tokens": 5,
                "cost_usd": None,
            },
        ),
    ]

    trace, _ = trace_rows(records, name="onboarding.run", subject_id="case-2")

    assert (trace.tokens_in, trace.tokens_out) == (110, 55)
    assert trace.cost_usd == pytest.approx(0.0001)
    assert trace.unpriced == 1


def test_trace_cost_is_zero_when_no_span_spent_tokens() -> None:
    records = [_rec("root000000000001", "replay.day", duration_ms=42.0)]

    trace, _ = trace_rows(records, name="replay.day", subject_id="2022-09-07")

    assert (trace.tokens_in, trace.tokens_out, trace.cost_usd) == (0, 0, 0.0)


def test_record_trace_logs_write_failure_without_breaking_work_and_writes_on_raise(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    written: list[tuple[Any, list[Any]]] = []

    class BrokenSession:
        def __init__(self, _engine: Any) -> None:
            pass

        def __enter__(self) -> BrokenSession:
            raise ConnectionError("secret-db-password")

        def __exit__(self, *args: object) -> None:
            return None

    monkeypatch.setattr("app.traces.Session", BrokenSession)
    with caplog.at_level(logging.ERROR, logger="ekyc"):
        with record_trace("onboarding.run", subject_id="case-3") as obs:
            obs.note(outcome="GREEN")
    err_lines = [
        json.loads(r.getMessage()) for r in caplog.records if r.levelno == logging.ERROR
    ]
    assert any(
        ln["event"] == "trace.write_failed" and ln["error_type"] == "ConnectionError"
        for ln in err_lines
    )
    assert "secret-db-password" not in caplog.text

    class FakeSession:
        def __init__(self, _engine: Any) -> None:
            self.items: list[Any] = []

        def __enter__(self) -> FakeSession:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def add(self, obj: Any) -> None:
            self.items.append(obj)

        def flush(self) -> None:
            pass

        def add_all(self, objs: list[Any]) -> None:
            self.items.extend(objs)

        def commit(self) -> None:
            written.append((self.items[0], self.items[1:]))

    monkeypatch.setattr("app.traces.Session", FakeSession)
    with pytest.raises(ValueError, match="work failed"):
        with record_trace("onboarding.run", subject_id="case-4"):
            with observe("planner.step"):
                raise ValueError("work failed")

    assert len(written) == 1
    trace, spans = written[0]
    assert trace.subject_id == "case-4" and trace.spans == 2
    assert all(s.status == "error" for s in spans)


def test_checks_that_run_at_once_count_their_wall_time_once() -> None:
    """A wave runs its checks in parallel: tool time is the time they cover, not their sum."""
    root = "root000000000001"
    records = [
        _rec(root, "onboarding.run", duration_ms=1000.0),
        _rec(
            "chk0000000000001",
            "check.run",
            parent_id=root,
            offset_ms=100.0,
            duration_ms=400.0,
        ),
        _rec(
            "chk0000000000002",
            "check.run",
            parent_id=root,
            offset_ms=150.0,
            duration_ms=300.0,
        ),
        _rec(
            "chk0000000000003",
            "check.run",
            parent_id=root,
            offset_ms=450.0,
            duration_ms=150.0,
        ),
        _rec(
            "chk0000000000004",
            "check.run",
            parent_id=root,
            offset_ms=800.0,
            duration_ms=100.0,
        ),
    ]
    trace, _ = trace_rows(records, name="onboarding.run")
    assert trace.tool_ms == 600.0  # 100-600 and 800-900; the sum would be 950
    assert trace.tool_ms <= trace.duration_ms
