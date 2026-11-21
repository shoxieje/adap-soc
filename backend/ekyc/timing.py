"""Latency: one clock and one rounding rule for every check and every run.

    t = Timer()
    with t.stage("load"):
        img = load_image(store, ref)
    with t.stage("infer"):
        p = model.run(img)
    t.total_ms   # -> CheckResult.latency_ms
    t.stages_ms  # -> CheckResult.timings_ms

Milliseconds are truncated to whole numbers, as `latency_ms` always was.
"""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager


class Timer:
    def __init__(self, clock: Callable[[], float] = time.perf_counter) -> None:
        self._clock = clock
        self._start = clock()
        self._stages: dict[str, float] = {}  # seconds

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        """Time the block, even if it raises; a stage entered twice adds up."""
        start = self._clock()
        try:
            yield
        finally:
            self._stages[name] = self._stages.get(name, 0.0) + self._clock() - start

    @property
    def stages_ms(self) -> dict[str, int]:
        return {name: int(s * 1000) for name, s in self._stages.items()}

    @property
    def total_ms(self) -> int:
        return int((self._clock() - self._start) * 1000)
