"""L1 for #12, the numbers that need more than a score per row (eval-plan §2 row 12, §3.2).

- **Alerts per 10,000 transactions.** An alert groups one sending account's flagged
  transactions in one calendar day (D-040), so it counts (account, day) pairs flagged at the C1
  threshold, not flagged transactions (those are `c1_flagged_per_10k_txns` in `l1`).
- **Recall per laundering pattern** at the C1 threshold, and for the laundering rows that no
  pattern lists (`UNPATTERNED`). A pattern with few rows has a wide interval, and in a resample
  that holds none of its rows its recall is undefined and left out (`l1_boot.interval`): the
  interval says on how many resamples it stands, and a pattern too thin for `min_valid` has no
  interval. `patterns` gives each pattern's row count, so the report prints n beside it.

The rows of each resample are the ones `l1.evaluate` uses for the same seed, so these numbers
are paired with its numbers.
"""

from typing import TypedDict

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.eval.metrics import bootstrap_rows
from ekyc.risk.aml.l1_boot import BOOTSTRAP_SEED, RESAMPLES, Interval, interval
from ekyc.risk.aml.l1_data import labels01


class Extras(TypedDict):
    numbers: dict[str, Interval]
    c1_alerts: int
    patterns: dict[str, int]  # laundering rows per pattern, `unpatterned` included


def _first_of_each_alert(
    flagged: npt.NDArray[np.bool_],
    groups: npt.NDArray[np.str_],
    days: npt.NDArray[np.int64],
) -> npt.NDArray[np.bool_]:
    """True on the first flagged row of each (account, day): the mark of one alert. Marking
    rows (not counting groups) lets a resample that draws an account twice count it twice."""
    account = np.unique(groups, return_inverse=True)[1]
    day = np.unique(days, return_inverse=True)[1]
    pair = account.astype(np.int64) * (int(day.max()) + 1) + day
    mark = np.zeros(len(flagged), dtype=bool)
    rows = np.flatnonzero(flagged)
    mark[rows[np.unique(pair[rows], return_index=True)[1]]] = True
    return mark


def evaluate_extras(
    y: npt.ArrayLike,
    model_score: npt.ArrayLike,
    groups: npt.ArrayLike,
    days: npt.ArrayLike,
    patterns: npt.ArrayLike,
    *,
    threshold: float,
    seed: int = BOOTSTRAP_SEED,
    resample_count: int = RESAMPLES,
) -> Extras:
    """`groups` is the **sending account** of each row (an alert is one sending account's day,
    D-040; another column would count other alerts), with no missing value; `days` the calendar
    day of each row (any integers); `patterns` the pattern of each laundering row, "" on a
    legitimate row (`l1_data.pattern_labels`). Checked before any resample."""
    labels = labels01(y)
    n = len(labels)
    m = np.asarray(model_score, dtype=np.float64)
    if pd.isna(np.asarray(groups)).any():
        raise ValueError("groups has a missing sending account")
    g = np.asarray(groups, dtype=str)
    d = np.asarray(days, dtype=np.int64)
    p = np.asarray(patterns, dtype=str)
    for name, a in (("model_score", m), ("groups", g), ("days", d), ("patterns", p)):
        if a.shape != (n,):
            raise ValueError(
                f"{name} has shape {a.shape}, y has ({n},): 1-d, same length"
            )
    if not np.isfinite(m).all():
        raise ValueError("model_score must be finite (no NaN or inf)")
    if ((p != "") != labels).any():
        raise ValueError("patterns: a pattern name on every laundering row, only there")
    if resample_count < 1:
        raise ValueError("resample_count must be at least 1")

    flagged = m >= threshold
    mark = _first_of_each_alert(flagged, g, d)
    kinds = sorted(set(p[labels]))

    def numbers(rows: npt.NDArray[np.int64] | slice) -> dict[str, float]:
        out: dict[str, float] = {
            "c1_alerts_per_10k": mark[rows].sum() / len(labels[rows]) * 1e4
        }
        for kind in kinds:
            mine = p[rows] == kind
            out[f"recall_{kind}"] = (
                (flagged[rows] & mine).sum() / mine.sum() if mine.any() else np.nan
            )
        return out

    point = numbers(slice(None))
    draws: dict[str, list[float]] = {name: [] for name in point}
    for rows in bootstrap_rows(labels, g, seed=seed, resamples=resample_count):
        for name, value in numbers(rows).items():
            draws[name].append(value)
    return {
        "numbers": {name: interval(point[name], draws[name]) for name in point},
        "c1_alerts": int(mark.sum()),
        "patterns": {kind: int((p == kind).sum()) for kind in kinds},
    }
