"""One seam for every timed, traced and logged unit of work: a check, a #12 window, an LLM
call, a job.

    with observe("replay.window", window="2022-09-07") as o:
        with o.timer.stage("score"):
            ...
        o.note(alerts=3)

The block runs inside the run's trace (`trace_scope`: the enclosing one if there is one), with
its own `Timer`. On exit one JSON log line goes out: the event, the trace id, latency and stage
times, and the fields given or noted (a noted `latency_ms` or `timings_ms` wins, for a check
that timed itself). An exception is logged as `<event>.crashed` with its type and the file and
line where it was raised, never its message (it may quote a field), and raised again.

Fields are ids, counts, statuses and versions only: never a name, an ID number, an image, a
prompt, a model answer or an amount. Field names follow the OpenTelemetry GenAI conventions
where one exists (`gen_ai.request.model`, ...), so spans can carry the same names later.
"""

import json
import logging
import time
import traceback
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ekyc.timing import Timer
from ekyc.trace import trace_scope

LOG = logging.getLogger("ekyc")


@dataclass(frozen=True)
class SpanRecord:
    trace_id: str
    span_id: str
    parent_id: str | None
    name: str
    started_at: datetime
    duration_ms: float
    status: str
    fields: dict[str, Any]


_current_span: ContextVar[str | None] = ContextVar("span_id", default=None)
span_sink: ContextVar[Callable[[SpanRecord], None] | None] = ContextVar(
    "span_sink", default=None
)


@contextmanager
def collecting_spans(sink: Callable[[SpanRecord], None]) -> Iterator[None]:
    token = span_sink.set(sink)
    try:
        yield
    finally:
        span_sink.reset(token)


@dataclass
class Observation:
    event: str
    trace_id: str
    timer: Timer
    logger: logging.Logger
    fields: dict[str, Any] = field(default_factory=dict)
    span_id: str = field(default_factory=lambda: uuid.uuid4().hex[:16])
    parent_id: str | None = None
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    _errored: bool = field(default=False, repr=False)

    def note(self, **fields: Any) -> None:
        self.fields.update(fields)

    def crashed(self, e: BaseException) -> None:
        """Log an exception the work catches and turns into a result (a crashed check)."""
        self._errored = True
        frame = traceback.extract_tb(e.__traceback__)[-1]
        self.logger.error(
            json.dumps(
                {
                    "event": f"{self.event}.crashed",
                    "trace_id": self.trace_id,
                    **self.fields,
                    "error_type": type(e).__name__,
                    # where it broke, without the message or locals (they may hold fields)
                    "where": f"{Path(frame.filename).name}:{frame.lineno}",
                }
            )
        )


def _span_status(o: Observation) -> str:
    if o._errored:
        return "error"
    if o.fields.get("outcome") in {"fallback", "blocked"}:
        return "flag"
    check_status = o.fields.get("status")
    if check_status == "error":  # a check that could not run is an error, not a finding
        return "error"
    if check_status is not None and check_status != "pass":
        return "flag"
    return "ok"


@contextmanager
def observe(
    event: str, *, logger: logging.Logger = LOG, **fields: Any
) -> Iterator[Observation]:
    with trace_scope() as trace_id:
        parent_id = _current_span.get()
        t0 = time.perf_counter()
        o = Observation(
            event,
            trace_id,
            Timer(),
            logger,
            dict(fields),
            parent_id=parent_id,
        )
        token = _current_span.set(o.span_id)
        try:
            yield o
        except Exception as e:
            o.crashed(e)
            raise
        except BaseException:
            o._errored = True
            raise
        finally:
            _current_span.reset(token)
            logger.info(
                json.dumps(
                    {
                        "event": event,
                        "trace_id": trace_id,
                        "latency_ms": o.timer.total_ms,
                        "timings_ms": o.timer.stages_ms,
                        **o.fields,
                    }
                )
            )
            sink = span_sink.get()
            if sink is not None:
                noted = o.fields.get("latency_ms")
                duration_ms = (
                    float(noted)
                    if isinstance(noted, int | float) and not isinstance(noted, bool)
                    else round((time.perf_counter() - t0) * 1000.0, 3)
                )
                sink(
                    SpanRecord(
                        trace_id=trace_id,
                        span_id=o.span_id,
                        parent_id=parent_id,
                        name=event,
                        started_at=o.started_at,
                        duration_ms=duration_ms,
                        status=_span_status(o),
                        fields=dict(o.fields),
                    )
                )
