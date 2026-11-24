"""What the L1 #12 harness (`l1.py`) reads: one part of the IBM file, B1 on a part, the laundering
pattern of each transaction, and the one metric `ekyc.eval.metrics` does not have (average
precision, which is not XGBoost's `aucpr`)."""

import re
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.risk.aml.data import TIMESTAMP_FORMAT, Part, load_hismall, rows_in
from ekyc.risk.aml.fx import usd_amounts
from ekyc.risk.aml.rules import RULES, velocity_rules

UNPATTERNED = (
    "unpatterned"  # a laundering row that no pattern of the pattern file lists
)
PATTERN_KEY_FIELDS = 10  # a pattern line is a CSV line: the 10 fields before the label


def labels01(y_true: npt.ArrayLike) -> npt.NDArray[np.bool_]:
    """The labels as booleans, only if they are 0/1 integers or booleans.

    `astype(bool)` alone would turn -1, 2 or 0.5 into a laundering row without a word.
    """
    y = np.asarray(y_true)
    if y.ndim != 1:
        raise ValueError("labels must be 1-d")
    if y.dtype.kind not in "biu" or not np.isin(y, [0, 1]).all():
        raise ValueError("labels must be 0/1 integers or booleans")
    return y.astype(bool)


def average_precision(y_true: npt.ArrayLike, score: npt.ArrayLike) -> float:
    """Area under the precision-recall curve as average precision: the sum over the distinct
    scores of (recall step) * (precision at that score). Equal scores are one step. Not
    XGBoost's `aucpr`, which interpolates differently, so the two are close, not equal."""
    y = labels01(y_true)
    s = np.asarray(score, dtype=np.float64)
    if y.shape != s.shape:
        raise ValueError("y_true and score must be the same length")
    if not np.isfinite(s).all():
        raise ValueError("scores must be finite: a NaN or inf score has no rank")
    if not y.any():
        raise ValueError("no positive rows: average precision is undefined")
    order = np.argsort(-s, kind="stable")
    y, s = y[order], s[order]
    tp, fp = np.cumsum(y), np.cumsum(~y)
    last = np.r_[
        np.flatnonzero(np.diff(s)), len(s) - 1
    ]  # the end of each run of equal scores
    precision = tp[last] / (tp[last] + fp[last])
    recall = tp[last] / tp[-1]
    return float(np.sum(np.diff(np.r_[0.0, recall]) * precision))


def b1_on(part: pd.DataFrame, fx: dict[str, Decimal]) -> dict[str, Any]:
    """B1 (any rule) on a part with labels: a point estimate and counts, no interval: a check
    that the figure D-041 gives on train comes back, not a headline."""
    rules = velocity_rules(part, usd_amounts(part, fx))
    hit = rules[list(RULES)].to_numpy().sum(axis=1) >= 1
    y = labels01(part["is_laundering"])
    if y.all() or not y.any():
        raise ValueError(
            "B1 needs laundering and legitimate rows: recall or FAR is undefined"
        )
    flagged, caught = int(hit.sum()), int((hit & y).sum())
    return {
        "transactions": len(y),
        "laundering": int(y.sum()),
        "flagged": flagged,
        "flagged_share": flagged / len(y),
        "caught": caught,
        "recall": caught / int(y.sum()),
        "false_alarm_rate": (flagged - caught) / int((~y).sum()),
    }


def load_part(source: Path, manifest: dict[str, Any], part: Part) -> pd.DataFrame:
    """The rows of one part, as `rows_in(load_hismall(source), manifest, part)` gives them, but
    without holding the whole file: the lines of the other parts are dropped as text, by their
    timestamp alone (fixed-width, so strings compare in time order), before anything is parsed.
    File order is kept, and so are `txn_id` and the index: each row keeps its 0-based row
    number in the whole file. The row and laundering counts are still checked against the
    manifest.

    The test part is refused: it is read once, through the sealed-test path (D-038), never here.
    """
    if part == "test":
        raise ValueError("load_part never reads the test part (D-038)")
    lo, hi = (
        datetime.fromisoformat(manifest["parts"][part][edge]).strftime(TIMESTAMP_FORMAT)
        for edge in ("start", "end")
    )
    row_numbers: list[int] = []
    with tempfile.TemporaryDirectory() as tmp:
        kept = Path(tmp) / source.name
        with (
            source.open(encoding="utf-8", newline="") as src,
            kept.open("w", encoding="utf-8", newline="") as out,
        ):
            header = next(src, None)
            if header is None:
                raise ValueError(f"{source} is empty: no header line")
            out.write(header)
            for number, line in enumerate(src):
                if lo <= line[: len(lo)] < hi:
                    out.write(line)
                    row_numbers.append(number)
        df = load_hismall(kept)
    df.index = pd.Index(row_numbers)
    df["txn_id"] = df.index.astype(str)
    return rows_in(df, manifest, part)


def slug(name: str) -> str:
    """`GATHER-SCATTER` -> `gather_scatter`: a name that is safe in a key and a column."""
    return re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "unnamed"


def load_patterns(path: Path) -> dict[tuple[str, ...], str]:
    """The laundering pattern of every transaction line in `HI-Small_Patterns.txt`.

    The file lists each laundering attempt between `BEGIN LAUNDERING ATTEMPT - <KIND>[: ...]`
    and `END LAUNDERING ATTEMPT`; each line between is a CSV line of `HI-Small_Trans.csv`
    without its header. The key is the 10 fields before the label (the frame's rows are
    matched on them); the value is the slugged kind. A line listed twice keeps its first kind.
    """
    patterns: dict[tuple[str, ...], str] = {}
    kind: str | None = None
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line.startswith("BEGIN LAUNDERING ATTEMPT"):
            kind = slug(line.partition(" - ")[2].partition(":")[0])
        elif line.startswith("END LAUNDERING ATTEMPT"):
            kind = None
        elif kind and line:
            fields = line.split(",")
            if len(fields) > PATTERN_KEY_FIELDS:
                patterns.setdefault(tuple(fields[:PATTERN_KEY_FIELDS]), kind)
    return patterns


def pattern_labels(
    part: pd.DataFrame, patterns: dict[tuple[str, ...], str]
) -> npt.NDArray[np.str_]:
    """The pattern of each row: "" for a legitimate row, the kind for a laundering row listed
    in the pattern file, `UNPATTERNED` for a laundering row that is not listed."""
    out = np.full(len(part), "", dtype=object)
    for i in np.flatnonzero(labels01(part["is_laundering"])):
        row = part.iloc[i]
        key = (
            row["at"].strftime(TIMESTAMP_FORMAT),
            row["from_bank"],
            row["from_account"].partition("/")[2],
            row["to_bank"],
            row["to_account"].partition("/")[2],
            row["amount_received"],
            str(row["receiving_currency"]),
            row["amount_paid"],
            str(row["payment_currency"]),
            str(row["payment_format"]),
        )
        out[i] = patterns.get(key, UNPATTERNED)
    return out.astype(str)
