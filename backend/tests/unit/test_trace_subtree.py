"""`GET /traces/{id}?root=`: one span's subtree of a trace."""

from datetime import UTC, datetime
from typing import Any, cast

import pytest
from sqlmodel import Session

from app.api.routes import traces as traces_route
from app.api.routes.traces import _subtree, get_trace
from app.models import Trace, TraceSpan, User


def _span(id: str, parent: str | None, start: float) -> TraceSpan:
    return TraceSpan(
        id=id,
        trace_id="t",
        parent_id=parent,
        name=id,
        kind="step",
        start_ms=start,
        duration_ms=1.0,
        status="ok",
        attrs={},
    )


def test_a_subtree_is_its_root_then_everything_under_it_and_nothing_else() -> None:
    spans = [  # the trace's order (by start); a child can start in its parent's millisecond
        _span("day", None, 0.0),
        _span("b-tool", "b", 5.0),  # ties with its parent and sorts first
        _span("b", "day", 5.0),
        _span("b-tool-sub", "b-tool", 5.0),
        _span("a", "day", 9.0),
        _span("a-tool", "a", 9.5),
        _span("b-late", "b", 12.0),
    ]
    assert [s.id for s in _subtree(spans, "b")] == [
        "b",
        "b-tool",
        "b-tool-sub",
        "b-late",
    ]
    assert [s.id for s in _subtree(spans, "a")] == ["a", "a-tool"]
    assert _subtree(spans, "nope") == []


def test_a_parent_cycle_does_not_hang_the_walk() -> None:
    spans = [_span("x", "y", 0.0), _span("y", "x", 0.0)]
    assert sorted(s.id for s in _subtree(spans, "x")) == ["x", "y"]


def test_get_trace_caps_detail_spans_and_keeps_root_past_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trace = Trace(
        trace_id="t",
        name="replay.day",
        started_at=datetime(2026, 11, 26, tzinfo=UTC),
        duration_ms=100.0,
        spans=5,
    )
    all_spans = [
        _span("day", None, 0.0),
        _span("early", "day", 1.0),
        _span("late", "day", 20.0),
        _span("late-child", "late", 21.0),
        _span("late-grandchild", "late-child", 22.0),
    ]

    class _Result:
        def __init__(self, value: Any) -> None:
            self._value = value

        def one_or_none(self) -> Any:
            return self._value

        def all(self) -> Any:
            return self._value

    class _FakeSession:
        def __init__(self) -> None:
            self._calls = 0

        def exec(self, stmt: Any) -> _Result:
            self._calls += 1
            if self._calls == 1:
                return _Result((trace, None, None))
            limit = getattr(stmt, "_limit", None)
            return _Result(all_spans[:limit] if limit is not None else list(all_spans))

    monkeypatch.setattr(traces_route, "MAX_DETAIL_SPANS", 2)
    reviewer = cast(User, object())

    whole = get_trace("t", cast(Session, _FakeSession()), reviewer, root=None)
    assert whole.trace.spans == 5
    assert [s.id for s in whole.spans] == ["day", "early"]

    sub = get_trace("t", cast(Session, _FakeSession()), reviewer, root="late")
    assert sub.trace.spans == 3
    assert [s.id for s in sub.spans] == ["late", "late-child"]
