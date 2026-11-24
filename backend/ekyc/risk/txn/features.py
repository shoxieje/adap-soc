"""#11 inputs and the baseline B1 (eval-plan §2 row 11), from a `data.load_paysim` frame.

**One window = one `step`** (one hour of the simulation). A row's numbers use the rows of its
own step and the rows of earlier steps, and nothing else: never a later step, never `is_fraud`,
never the row order. It is scored when its step closes, as #12 scores at the close of its window
(D-040). The balance columns and `isFlaggedFraud` are not in the frame (data.py).

**B1, the velocity rules** (eval-plan: "B1 velocity rules only"; D-041 for #12, the same
minimums; the file `risk/aml/rules.py` is #12's and is not changed). Three binary rules per
account per step:

- `RAPID_FAN_OUT`: the sending account sent to at least 5 distinct accounts;
- `RAPID_FAN_IN`: the receiving account got from at least 3 distinct accounts, unless it is a
  merchant (many payers to a merchant is its job);
- `BURST_OUT`: the sending account sent at least 10 transactions.

Assumption (recorded in the PR): `PASS_THROUGH` of #12 is not carried over. It needs an account
to receive and then send in the same step, and in PaySim a sending account rarely appears twice.
A rule is a feature and the baseline, never a verdict.
"""

from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.risk.txn.data import TYPES

RAPID_FAN_OUT_MIN = 5
RAPID_FAN_IN_MIN = 3
BURST_OUT_MIN = 10
RULES = ("RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT")
FEATURES = (
    *(f"type_{t}" for t in TYPES),
    "amount_log",
    "hour_of_day",
    "dest_is_merchant",
    "orig_txns_step",
    "orig_dests_step",
    "dest_txns_step",
    "dest_origs_step",
    "dest_amount_step_log",
    "orig_prior_txns",
    "dest_prior_txns",
)
MODEL_INPUTS = (*FEATURES, *RULES)

Int = npt.NDArray[np.int64]
_MIX = np.int64(0x9E3779B97F4A7C1)  # an odd multiplier: pairs of ids stay distinct


def _ids(*columns: Int) -> Int:
    """A dense id for each distinct combination of `columns` (int64 arithmetic wraps: a
    collision needs two 64-bit hashes to agree, about 1e-6 over the file)."""
    key = columns[0]
    for column in columns[1:]:
        key = key * _MIX + column
    return np.unique(key, return_inverse=True)[1].astype(np.int64)


def _distinct(group: Int, member: Int) -> Int:
    """Per row: how many distinct `member` values its `group` holds."""
    pair = _ids(group, member)
    first = np.unique(pair, return_index=True)[1]
    return np.bincount(group[first], minlength=group.max() + 1)[group]


def _prior(account: Int, step: Int) -> Int:
    """Per row: rows of the same account in earlier steps (the same step does not count)."""
    order = np.lexsort((step, account))
    a, s = account[order], step[order]
    new_account = np.r_[True, a[1:] != a[:-1]]
    new_block = new_account | np.r_[True, s[1:] != s[:-1]]
    first_of_account = np.maximum.accumulate(
        np.where(new_account, np.arange(len(a)), 0)
    )
    before = (np.arange(len(a)) - first_of_account)[new_block]
    out = np.empty(len(a), dtype=np.int64)
    out[order] = before[np.cumsum(new_block) - 1]
    return out


def inputs(df: pd.DataFrame) -> pd.DataFrame:
    """The `MODEL_INPUTS` of each row of `df`, in its order and index.

    Give it every step up to the last one you need, from step 1: `orig_prior_txns` and
    `dest_prior_txns` count only the steps present in `df`, so a part cut out of the file on
    its own (`rows_in(df, manifest, "val")`) restarts them at 0 at its first step. Cut the
    result, not the input: `inputs(df[df["step"] < end])`, then select the part's rows.
    """
    if df.empty:
        return pd.DataFrame(
            {c: np.empty(0, dtype=np.float32) for c in MODEL_INPUTS}, index=df.index
        )
    step = df["step"].to_numpy(np.int64)
    orig, dest = df["orig"].to_numpy(np.int64), df["dest"].to_numpy(np.int64)
    amount = df["amount"].to_numpy(np.float64)
    orig_step, dest_step = _ids(orig, step), _ids(dest, step)
    out: dict[str, npt.NDArray[Any]] = {
        f"type_{t}": (df["type"].to_numpy() == i).astype(np.int8)
        for i, t in enumerate(TYPES)
    }
    out |= {
        "amount_log": np.log1p(amount),
        "hour_of_day": (step - 1) % 24,
        "dest_is_merchant": df["dest_is_merchant"].to_numpy().astype(np.int8),
        "orig_txns_step": np.bincount(orig_step)[orig_step],
        "orig_dests_step": _distinct(orig_step, dest),
        "dest_txns_step": np.bincount(dest_step)[dest_step],
        "dest_origs_step": _distinct(dest_step, orig),
        "dest_amount_step_log": np.log1p(
            np.bincount(dest_step, weights=amount)[dest_step]
        ),
        "orig_prior_txns": _prior(orig, step),
        "dest_prior_txns": _prior(dest, step),
    }
    out["RAPID_FAN_OUT"] = out["orig_dests_step"] >= RAPID_FAN_OUT_MIN
    out["RAPID_FAN_IN"] = (out["dest_origs_step"] >= RAPID_FAN_IN_MIN) & (
        out["dest_is_merchant"] == 0
    )
    out["BURST_OUT"] = out["orig_txns_step"] >= BURST_OUT_MIN
    frame = pd.DataFrame(out, index=df.index)
    frame[list(RULES)] = frame[list(RULES)].astype(np.int8)
    return frame[list(MODEL_INPUTS)].astype(np.float32)


def b1(df: pd.DataFrame) -> npt.NDArray[np.int64]:
    """Per row, how many of the `RULES` it hit (0 to 3): B1 flags at least one."""
    return inputs(df)[list(RULES)].to_numpy().sum(axis=1).astype(np.int64)
