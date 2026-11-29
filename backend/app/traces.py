"""Build and persist `Trace` and `TraceSpan` rows from collected `ekyc.observe` spans."""

import json
import logging
import uuid
from collections.abc import Iterator, Sequence, Set
from contextlib import contextmanager

from sqlmodel import Session

from app.core.db import engine
from app.models import Trace, TraceSpan
from ekyc.observe import Observation, SpanRecord, collecting_spans, observe

LOG = logging.getLogger("ekyc")

_SPAN_KINDS = {
    "llm.call": "llm",
    "tool.call": "tool",
    "check.run": "check",
}
_EXTRACTED_FIELDS = frozenset(
    {
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "cost_usd",
    }
)


# A follow-up of a case's `onboarding.run` (the reviewer summary), not a run of its own: it
# carries no outcome, and the overview's run counts leave it out.
EXPLAINER_TRACE = "agent.explainer"


def _int_field(value: object) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _float_field(value: object) -> float | None:
    return (
        float(value)
        if isinstance(value, int | float) and not isinstance(value, bool)
        else None
    )


def wall_ms(spans: Sequence[TraceSpan], kinds: Set[str]) -> float:
    """The wall time the spans of these kinds cover: overlapping spans (the checks of one
    wave run at the same time) count once, so the shares of a trace never pass 100%."""
    covered, end = 0.0, float("-inf")
    for s in sorted((s for s in spans if s.kind in kinds), key=lambda s: s.start_ms):
        start, stop = max(s.start_ms, end), s.start_ms + s.duration_ms
        if stop > start:
            covered += stop - start
        end = max(end, stop)
    return covered


def trace_rows(
    records: list[SpanRecord],
    *,
    name: str,
    subject_id: str | None = None,
    user_id: uuid.UUID | None = None,
    outcome: str | None = None,
) -> tuple[Trace, list[TraceSpan]]:
    """Roll a run's collected `SpanRecord`s into one `Trace` and its `TraceSpan` rows."""
    roots = [r for r in records if r.parent_id is None]
    if len(roots) != 1:
        raise ValueError(f"expected exactly one root span, got {len(roots)}")
    root = roots[0]

    spans: list[TraceSpan] = []
    for rec in records:
        raw_model = rec.fields.get("gen_ai.request.model")
        model = raw_model if isinstance(raw_model, str) else None
        tokens_in = _int_field(rec.fields.get("gen_ai.usage.input_tokens"))
        tokens_out = _int_field(rec.fields.get("gen_ai.usage.output_tokens"))
        span_cost = _float_field(rec.fields.get("cost_usd"))
        attrs = {
            k: v
            for k, v in rec.fields.items()
            if k not in _EXTRACTED_FIELDS and isinstance(v, str | int | float | bool)
        }
        spans.append(
            TraceSpan(
                id=rec.span_id,
                trace_id=root.trace_id,
                parent_id=rec.parent_id,
                name=rec.name,
                kind=_SPAN_KINDS.get(rec.name, "step"),
                start_ms=round(
                    (rec.started_at - root.started_at).total_seconds() * 1000.0, 3
                ),
                duration_ms=rec.duration_ms,
                status=rec.status,
                model=model,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
                cost_usd=span_cost,
                attrs=attrs,
            )
        )

    # Priced calls are summed; a call with tokens and no price is counted, never added as $0.
    unpriced = sum(
        1 for s in spans if (s.tokens_in > 0 or s.tokens_out > 0) and s.cost_usd is None
    )
    total_cost = round(
        sum((s.cost_usd for s in spans if s.cost_usd is not None), 0.0), 8
    )
    trace = Trace(
        trace_id=root.trace_id,
        name=name,
        subject_id=subject_id,
        user_id=user_id,
        started_at=root.started_at,
        duration_ms=root.duration_ms,
        llm_ms=round(wall_ms(spans, {"llm"}), 3),
        tool_ms=round(wall_ms(spans, {"tool", "check"}), 3),
        outcome=outcome,
        spans=len(spans),
        tokens_in=sum(s.tokens_in for s in spans),
        tokens_out=sum(s.tokens_out for s in spans),
        cost_usd=total_cost,
        unpriced=unpriced,
    )
    return trace, spans


@contextmanager
def record_trace(
    name: str,
    *,
    subject_id: str | None = None,
    user_id: uuid.UUID | None = None,
) -> Iterator[Observation]:
    """Collect every `observe()` span under a root span and write them in a separate session.

    Writes even when the block raises (then re-raises). A database error is logged with its
    type only (`trace.write_failed`) and swallowed so tracing never breaks real work.
    """
    records: list[SpanRecord] = []
    root_obs: Observation | None = None
    try:
        with (
            collecting_spans(records.append),
            observe(name, subject_id=subject_id) as o,
        ):
            root_obs = o
            yield o
    finally:
        if records:
            raw_outcome = (
                root_obs.fields.get("outcome") if root_obs is not None else None
            )
            outcome = raw_outcome if isinstance(raw_outcome, str) else None
            try:
                trace, spans = trace_rows(
                    records,
                    name=name,
                    subject_id=subject_id,
                    user_id=user_id,
                    outcome=outcome,
                )
                with Session(engine) as session:
                    session.add(trace)
                    session.flush()
                    session.add_all(spans)
                    session.commit()
            except Exception as e:
                LOG.error(
                    json.dumps(
                        {
                            "event": "trace.write_failed",
                            "trace_id": root_obs.trace_id if root_obs else None,
                            "error_type": type(e).__name__,
                        }
                    )
                )
