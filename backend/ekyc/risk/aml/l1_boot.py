"""The bootstrap of the L1 #12 harness (eval-plan §1.1: 1,000 resamples, 95%, whole groups).

The draws are `metrics.bootstrap_rows`, made **once** per resample, and the caller computes
every number on those rows, so the numbers of one run are *paired*: a gap between the model and
B1 is a difference inside each resample, not between two separate intervals. `bootstrap_ci`
uses the same draws, so the same seed gives the same rows.
"""

import math
from collections.abc import Sequence
from typing import TypedDict

import numpy as np

BOOTSTRAP_SEED = 20261122  # one seed, shared by every interval of a run
RESAMPLES = 1000
LEVEL = 0.95


def min_valid(level: float = LEVEL) -> int:
    """The fewest defined resamples an interval stands on: below 2 / (1 - level) (40 at 95%),
    each tail would rest on less than one draw."""
    return math.ceil(2 / (1 - level))


class Interval(TypedDict):
    """One number: its value on all rows, its interval, how many resamples had a value, and
    how many were drawn. `None` where the value or the interval is undefined."""

    value: float | None
    lo: float | None
    hi: float | None
    valid: int
    resamples: int


def interval(value: float, draws: Sequence[float], *, level: float = LEVEL) -> Interval:
    """The percentile interval of `draws` over the resamples where the number is defined.

    A number is undefined (NaN) in a resample where it has no value: precision when nothing is
    flagged, a ratio over a zero rate, the recall of a pattern with no row in it. Those
    resamples are left out, so the interval is conditional on the number being defined, and
    `valid` of `resamples` says on how many it stands. With fewer than `min_valid(level)`
    defined resamples there is no interval. An infinite draw is an error: a number with no
    value is NaN, never inf.
    """
    seen = np.asarray(draws, dtype=np.float64)
    if np.isinf(seen).any() or np.isinf(value):
        raise ValueError("an infinite draw: a number with no value must be NaN")
    seen = seen[~np.isnan(seen)]
    lo = hi = None
    if len(seen) >= min_valid(level):
        a, b = np.quantile(seen, [(1 - level) / 2, (1 + level) / 2])
        lo, hi = float(a), float(b)
    return {
        "value": None if np.isnan(value) else float(value),
        "lo": lo,
        "hi": hi,
        "valid": int(len(seen)),
        "resamples": len(draws),
    }
