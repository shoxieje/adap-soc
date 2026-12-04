"""Operating points on a check's score (eval-plan §2, §3.2).

A row is flagged by the same rule as `status_from_score`: score >= threshold for
`higher_is_riskier`, score < threshold for `higher_is_safer` (a safer score passes at the
threshold itself). Every rate is a plain ratio of counts; the false-alarm rate is flagged
legitimate / legitimate.

The biometric and document names map onto these functions, with the attack (or impostor)
rows as the positives. Always pass the check's `cfg.direction`: #4 forgery is
`higher_is_riskier`, #5 face match and #6 liveness are `higher_is_safer`.
- APCER target (attacks let through), e.g. #4, #6: `false_alarm_rate_at_recall(recall=1 -
  apcer, direction=...)`; its `false_alarm_rate` is the BPCER there.
- BPCER target (genuine rows flagged): `recall_at_false_alarm_rate(false_alarm_rate=bpcer,
  direction=...)`; APCER = 1 - its `recall`.
- FAR target for #5 face match (impostor pairs positive): `false_alarm_rate_at_recall(recall=1
  - far, direction="higher_is_safer")`; its `false_alarm_rate` is the FRR.
"""

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import get_args

import numpy as np
import numpy.typing as npt

from ekyc.contracts.check import Direction

Metric = Callable[[npt.NDArray[np.bool_], npt.NDArray[np.float64]], float]


@dataclass(frozen=True)
class OperatingPoint:
    threshold: float
    recall: float
    false_alarm_rate: float
    precision: float | None  # None when nothing is flagged
    flagged: int
    positives: int
    negatives: int


@dataclass(frozen=True)
class ConfidenceInterval:
    point: float
    lower: float
    upper: float
    level: float
    resamples: int


def _arrays(
    y_true: npt.ArrayLike, score: npt.ArrayLike
) -> tuple[npt.NDArray[np.bool_], npt.NDArray[np.float64]]:
    labels = np.asarray(y_true)
    s = np.asarray(score, dtype=np.float64)
    if labels.shape != s.shape or labels.ndim != 1:
        raise ValueError("y_true and score must be 1-d and the same length")
    if labels.dtype.kind not in "biu" or not np.isin(labels, [0, 1]).all():
        raise ValueError("y_true must be 0/1 integers or booleans")
    if not np.isfinite(s).all():
        raise ValueError("score must be finite (no NaN or inf)")
    y = labels.astype(bool)
    if not y.any():
        raise ValueError("no positive rows: recall is undefined")
    if not (~y).any():
        raise ValueError("no negative rows: the false-alarm rate is undefined")
    return y, s


def _riskier(direction: Direction) -> bool:
    if direction not in get_args(Direction):
        raise ValueError(f"direction must be one of {get_args(Direction)}")
    return direction == "higher_is_riskier"


def _count(n: int, rate: float) -> float:
    """rate * n, snapped to the whole count it rounds from.

    0.29 * 100 is 28.999999999999996 and (1/3) * 3 can land off 1 in binary float; both mean a
    whole count, and ceil/floor must not move it by one row.
    """
    x = rate * n
    whole = round(x)
    return whole if math.isclose(x, whole, rel_tol=1e-9, abs_tol=1e-9) else x


def at_threshold(
    y_true: npt.ArrayLike,
    score: npt.ArrayLike,
    threshold: float,
    direction: Direction = "higher_is_riskier",
) -> OperatingPoint:
    """Flag by `status_from_score`'s rule and count."""
    if math.isnan(threshold):
        raise ValueError("threshold must not be NaN")
    y, s = _arrays(y_true, score)
    flagged = s >= threshold if _riskier(direction) else s < threshold
    tp = int((flagged & y).sum())
    fp = int((flagged & ~y).sum())
    n_pos, n_neg = int(y.sum()), int((~y).sum())
    return OperatingPoint(
        threshold=float(threshold),
        recall=tp / n_pos,
        false_alarm_rate=fp / n_neg,
        precision=tp / (tp + fp) if tp + fp else None,
        flagged=tp + fp,
        positives=n_pos,
        negatives=n_neg,
    )


def false_alarm_rate_at_recall(
    y_true: npt.ArrayLike,
    score: npt.ArrayLike,
    recall: float,
    direction: Direction = "higher_is_riskier",
) -> OperatingPoint:
    """The threshold that flags the fewest rows while catching at least `recall` of the positives.

    The threshold sits at the k-th positive: the k-th highest score when riskier, and the
    smallest float above the k-th lowest score when safer (flagged at <).
    """
    if not 0 < recall <= 1:
        raise ValueError("recall must be in (0, 1]")
    y, s = _arrays(y_true, score)
    k = max(
        1, math.ceil(_count(int(y.sum()), recall))
    )  # any recall > 0 needs one catch
    if _riskier(direction):
        # the k-th highest positive sets the threshold (flagged at >=)
        threshold = float(np.sort(s[y])[::-1][k - 1])
    else:
        threshold = float(np.nextafter(np.sort(s[y])[k - 1], np.inf))
    return at_threshold(y, s, threshold, direction)


def recall_at_false_alarm_rate(
    y_true: npt.ArrayLike,
    score: npt.ArrayLike,
    false_alarm_rate: float,
    direction: Direction = "higher_is_riskier",
) -> OperatingPoint:
    """The threshold that flags the most rows while the false-alarm rate stays within budget.

    Ties with the first legitimate row over budget are not flagged, so the rate never
    exceeds the budget. Riskier returns the lowest observed score above that row (the
    conservative end of the equivalent thresholds), or inf when none is above it (nothing
    flagged). Safer returns that row's score; at full budget it is inf (everything flagged).
    """
    if not 0 <= false_alarm_rate <= 1:
        raise ValueError("false_alarm_rate must be in [0, 1]")
    y, s = _arrays(y_true, score)
    n_neg = int((~y).sum())
    allowed = math.floor(_count(n_neg, false_alarm_rate))  # false alarms allowed
    riskier = _riskier(direction)
    if allowed >= n_neg:
        return at_threshold(y, s, float(s.min()) if riskier else math.inf, direction)
    neg_scores = np.sort(s[~y])
    if riskier:
        # the first legitimate row that must stay unflagged
        cutoff = neg_scores[::-1][allowed]
        above = s[s > cutoff]
        threshold = float(above.min()) if above.size else math.inf
    else:
        # flagged at <, so that legitimate row stays unflagged
        threshold = float(neg_scores[allowed])
    return at_threshold(y, s, threshold, direction)


def bootstrap_rows(
    y: npt.NDArray[np.bool_],
    groups: npt.ArrayLike | None,
    *,
    seed: int,
    resamples: int,
) -> Iterator[npt.NDArray[np.int64]]:
    """The row indices of each of `resamples` stratified bootstrap draws.

    Rows sharing a `groups` id are drawn together (without `groups`, every row is its own
    group). The groups that hold a positive row and the others are drawn separately, each
    with replacement at its own size, so every draw keeps both classes. The same seed gives
    the same rows: `bootstrap_ci` uses these draws, and so does a caller that needs several
    numbers on one draw (paired numbers, as in the L1 #12 harness).
    """
    if resamples < 1:
        raise ValueError("resamples must be at least 1")
    if y.ndim != 1:
        raise ValueError("y_true must be 1-d")
    if not y.any():
        raise ValueError("no positive rows: nothing to stratify on")
    if groups is None:
        group = np.arange(len(y))  # every row its own group
    else:
        g = np.asarray(groups)
        if g.shape != y.shape:
            raise ValueError("groups must be 1-d and the same length as y_true")
        group = np.unique(g, return_inverse=True)[1]
    size = np.bincount(group)
    start = np.cumsum(size) - size  # where each group begins in `order`
    order = np.argsort(group, kind="stable")
    has_positive = np.bincount(group, weights=y) > 0
    pos_groups, neg_groups = np.flatnonzero(has_positive), np.flatnonzero(~has_positive)
    if len(neg_groups) == 0:
        raise ValueError("every group holds a positive row: no legitimate-only group")
    rng = np.random.default_rng(seed)
    for _ in range(resamples):
        picks = np.concatenate(
            [
                rng.choice(pos_groups, len(pos_groups)),
                rng.choice(neg_groups, len(neg_groups)),
            ]
        )
        n = size[picks]
        # the rows of every picked group, in one vectorised gather
        offset = np.repeat(start[picks] - (np.cumsum(n) - n), n)
        yield order[np.arange(n.sum()) + offset]


def bootstrap_document_rows(
    groups: npt.ArrayLike, *, seed: int, resamples: int
) -> Iterator[npt.NDArray[np.int64]]:
    """Unstratified whole-document draws for multiclass/quality cohorts.

    A document can contain several classes, so binary positive/negative strata do not
    apply. Draw the original number of documents and retain every capture of each pick.
    """
    group = np.asarray(groups)
    if group.ndim != 1 or not len(group) or resamples < 1:
        raise ValueError("nonempty 1-d groups and positive resamples are required")
    inverse = np.unique(group, return_inverse=True)[1]
    members = [np.flatnonzero(inverse == i) for i in range(int(inverse.max()) + 1)]
    rng = np.random.default_rng(seed)
    for _ in range(resamples):
        picks = rng.integers(0, len(members), len(members))
        yield np.concatenate([members[int(i)] for i in picks])


def bootstrap_ci(
    metric: Metric,
    y_true: npt.ArrayLike,
    score: npt.ArrayLike,
    *,
    seed: int,
    groups: npt.ArrayLike | None = None,
    resamples: int = 1000,
    level: float = 0.95,
) -> ConfidenceInterval:
    """Percentile bootstrap of `metric` (eval-plan §1.1: 1,000 resamples, 95%).

    Stratified: the positive and the legitimate rows are resampled separately, so every
    resample keeps both classes and (without `groups`) the class balance of the test split.

    `groups` is for rows that are not independent (one laundering pattern, one account's
    transactions, one face identity): rows sharing a group id are resampled together, which
    is what keeps the interval honest. The strata are then groups that hold a positive row and
    groups that hold none. The draws are `bootstrap_rows`'.
    """
    if not 0 < level < 1:
        raise ValueError("level must be in (0, 1)")
    if resamples < 1:
        raise ValueError("resamples must be at least 1")
    y, s = _arrays(y_true, score)
    values = np.array(
        [
            metric(y[rows], s[rows])
            for rows in bootstrap_rows(y, groups, seed=seed, resamples=resamples)
        ]
    )
    alpha = (1 - level) / 2
    lower, upper = np.quantile(values, [alpha, 1 - alpha])
    return ConfidenceInterval(
        point=metric(y, s),
        lower=float(lower),
        upper=float(upper),
        level=level,
        resamples=resamples,
    )
