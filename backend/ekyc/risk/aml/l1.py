"""L1 for #12 on the validation part: the model against B1, with 95% intervals (eval-plan §2, row 12).

**What is measured.** The unit is the transaction: a row is flagged by `score >= threshold`, and
the false-alarm rate (FAR) is flagged legitimate / legitimate transactions (`ekyc.eval.metrics`,
eval-plan §3.2). Every number has a 95% bootstrap interval over whole sending accounts, from one
draw of rows per resample (`l1_boot`), so the numbers of one run are paired.

**The model** is the pinned run of `ekyc/models.yaml` featured as the replay does (D-040).
Reported: average precision (not XGBoost's `aucpr`), the operating point at the C1 threshold
(recall, FAR, precision, F1 of the laundering class, flagged per 10,000), recall at FAR 0.1% and
1%, FAR at recall 80%. The alerts per 10,000 of eval-plan §3.2 (one per account and day) are in
`l1_extras`.

**B1** (D-041) is the four velocity rules. Two readings, both reported: (a) *binary*, "any rule
hit"; (b) *ranked*, the number of rules hit (0-4) as the score: the points `rules >= k`. B1
cannot reach recall 80% except by flagging every row.

**The fair comparison** is at B1's own recall: the model's FAR at the recall B1 reaches, and the
gap to B1's FAR, inside each resample. Recall 80% is not a point B1 has. A B1 point that catches
fewer than `MIN_CAUGHT` laundering rows is not compared. The model's point is its highest
threshold that reaches B1's recall, on the rows being measured (the whole part, then each
resample): tied scores are flagged together, so the model's recall there is at least B1's and is
reported (`model_recall_at_b1_k*_recall`). Choosing the point on the measured rows is a
comparison of two curves, not a deployed threshold: the deployed one is the C1 threshold.

**Honesty.** The validation part chose the model run, its early stopping and the C1 threshold
(D-038), so a model number here is optimistic: the figure of record is the test part, read once
through `ekyc.registry.read_sealed` (eval-plan §1.1); this harness never reads it. B1 is both the
baseline and four of the model's inputs.
"""

from typing import TypedDict

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.eval.metrics import (
    at_threshold,
    bootstrap_rows,
    false_alarm_rate_at_recall,
    recall_at_false_alarm_rate,
)
from ekyc.risk.aml.l1_boot import BOOTSTRAP_SEED, RESAMPLES, Interval, interval
from ekyc.risk.aml.l1_data import average_precision, labels01

FAR_POINTS = (0.001, 0.01)
RECALL_TARGET = 0.8
MIN_CAUGHT = 30  # laundering rows a B1 point must catch to be compared with the model
B1_POINTS = (1, 2, 3, 4)  # B1 flags a row when it hits at least this many rules
B1_RULE_COUNTS = (0, 1, 2, 3, 4)  # rules_hit: how many of the four rules a row hit
COMPARED_K = (1, 2)  # the B1 points the model is compared with


class B1Counts(TypedDict):
    caught: dict[str, int]  # laundering rows each B1 point catches, key `k1`..`k4`
    flagged: dict[str, int]


class Counts(TypedDict):
    transactions: int
    laundering: int
    legitimate: int
    groups: int
    c1_flagged: int
    b1: B1Counts


class Evaluation(TypedDict):
    numbers: dict[str, Interval]
    counts: Counts
    compared_b1_points: dict[str, bool]


def _ratio(a: float, b: float) -> float:
    return a / b if b > 0 else np.nan


def _numbers(
    y: npt.NDArray[np.bool_],
    m: npt.NDArray[np.float64],
    r: npt.NDArray[np.float64],
    threshold: float,
) -> dict[str, float]:
    """Every number on one set of rows. NaN where a number has no value there."""
    op = at_threshold(y, m, threshold)
    out = {
        "average_precision": average_precision(y, m),
        "c1_recall": op.recall,
        "c1_far": op.false_alarm_rate,
        "c1_precision": np.nan if op.precision is None else op.precision,
        "c1_f1": 2 * op.recall * op.positives / (op.flagged + op.positives),
        "c1_flagged_per_10k_txns": op.flagged / len(y) * 1e4,
    }
    for far in FAR_POINTS:
        out[f"recall_at_far_{far:g}"] = recall_at_false_alarm_rate(y, m, far).recall
    out["far_at_recall_80"] = false_alarm_rate_at_recall(
        y, m, RECALL_TARGET
    ).false_alarm_rate
    for k in B1_POINTS:
        b1 = at_threshold(y, r, k)
        out[f"b1_k{k}_recall"] = b1.recall
        out[f"b1_k{k}_far"] = b1.false_alarm_rate
        if k == 1:
            out["b1_k1_precision"] = np.nan if b1.precision is None else b1.precision
        if k in COMPARED_K:
            at_b1 = recall_there = np.nan
            if b1.recall > 0:
                point = false_alarm_rate_at_recall(y, m, b1.recall)
                at_b1, recall_there = point.false_alarm_rate, point.recall
            out[f"model_far_at_b1_k{k}_recall"] = at_b1
            out[f"model_recall_at_b1_k{k}_recall"] = recall_there
            out[f"far_gap_k{k}"] = b1.false_alarm_rate - at_b1
            out[f"far_ratio_k{k}"] = _ratio(b1.false_alarm_rate, at_b1)
    out["b1_rank_far_at_recall_80"] = false_alarm_rate_at_recall(
        y, r, RECALL_TARGET
    ).false_alarm_rate
    return out


def evaluate(
    y: npt.ArrayLike,
    model_score: npt.ArrayLike,
    rules_hit: npt.ArrayLike,
    groups: npt.ArrayLike,
    *,
    threshold: float,
    seed: int = BOOTSTRAP_SEED,
    resample_count: int = RESAMPLES,
) -> Evaluation:
    """Every number of the report with its interval.

    `y` is 0/1; `model_score` the model's score; `rules_hit` the count (0-4) of velocity rules
    a row hit; `groups` the sending account (no missing value). The inputs are checked before
    the first resample.
    """
    labels = labels01(y)
    n = len(labels)
    m = np.asarray(model_score, dtype=np.float64)
    r = np.asarray(rules_hit, dtype=np.float64)
    g = np.asarray(groups)
    for name, a in (("model_score", m), ("rules_hit", r), ("groups", g)):
        if a.shape != (n,):
            raise ValueError(
                f"{name} has shape {a.shape}, y has ({n},): 1-d, same length"
            )
    if not np.isfinite(m).all():
        raise ValueError("model_score must be finite (no NaN or inf)")
    if not (np.isin(r, B1_RULE_COUNTS)).all():
        raise ValueError("rules_hit must be a whole number of rules from 0 to 4")
    if pd.isna(g).any():
        raise ValueError("groups has a missing sending account")
    if not labels.any() or labels.all():
        raise ValueError("both laundering and legitimate rows are needed")
    if resample_count < 1:
        raise ValueError("resample_count must be at least 1")

    point = _numbers(labels, m, r, threshold)
    draws: dict[str, list[float]] = {name: [] for name in point}
    for rows in bootstrap_rows(labels, g, seed=seed, resamples=resample_count):
        for name, value in _numbers(labels[rows], m[rows], r[rows], threshold).items():
            draws[name].append(value)
    caught = {k: int(((r >= k) & labels).sum()) for k in B1_POINTS}
    return {
        "numbers": {name: interval(point[name], draws[name]) for name in point},
        "counts": {
            "transactions": n,
            "laundering": int(labels.sum()),
            "legitimate": int((~labels).sum()),
            "groups": int(len(np.unique(g))),
            "c1_flagged": int((m >= threshold).sum()),
            "b1": {
                "caught": {f"k{k}": caught[k] for k in B1_POINTS},
                "flagged": {f"k{k}": int((r >= k).sum()) for k in B1_POINTS},
            },
        },
        "compared_b1_points": {f"k{k}": caught[k] >= MIN_CAUGHT for k in COMPARED_K},
    }
