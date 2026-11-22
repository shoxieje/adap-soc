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
import traceback
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ekyc.timing import Timer
from ekyc.trace import trace_scope

LOG = logging.getLogger("ekyc")


@dataclass
class Observation:
    event: str
    trace_id: str
    timer: Timer
    logger: logging.Logger
    fields: dict[str, Any] = field(default_factory=dict)

    def note(self, **fields: Any) -> None:
        self.fields.update(fields)

    def crashed(self, e: BaseException) -> None:
        """Log an exception the work catches and turns into a result (a crashed check)."""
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


@contextmanager
def observe(
    event: str, *, logger: logging.Logger = LOG, **fields: Any
) -> Iterator[Observation]:
    with trace_scope() as trace_id:
        o = Observation(event, trace_id, Timer(), logger, dict(fields))
        try:
            yield o
        except Exception as e:
            o.crashed(e)
            raise
        finally:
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
