"""One trace id per run, so every check row and log line of one onboarding run can be found
together.

    with trace_scope() as trace_id:   # reuses the enclosing trace if there is one
        ...                           # run_check below records the same id
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_trace_id: ContextVar[str | None] = ContextVar("trace_id", default=None)


@contextmanager
def trace_scope() -> Iterator[str]:
    existing = _trace_id.get()
    if existing is not None:
        yield existing
        return
    trace_id = uuid.uuid4().hex
    token = _trace_id.set(trace_id)
    try:
        yield trace_id
    finally:
        _trace_id.reset(token)
