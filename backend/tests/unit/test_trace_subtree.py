"""`GET /traces/{id}?root=`: one span's subtree of a trace."""

from app.api.routes.traces import _subtree
from app.models import TraceSpan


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
