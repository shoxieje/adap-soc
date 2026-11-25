"""Replay, the computing half: one window in, alert candidates out.

A window is one calendar day of the file's naive timestamps, scored when it closes (D-040).
`score_window` features the window with `model.inputs`, scores it, and groups the flagged
transactions into one `AlertCandidate` per sending account, the shape of T1's alert. Whether a
transaction is flagged is the caller's `is_flagged(score)`: T1 lives in the policy, which this
package may not import, so the service layer hands T1's own test in and no second copy exists
here. Nothing here opens an alert, writes a row or locks an account.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

import numpy as np
import numpy.typing as npt
import pandas as pd

from ekyc.contracts.alert import AlertExplanation, TransactionExplanation
from ekyc.risk.aml.model import AmlModel, inputs
from ekyc.risk.aml.rules import RULES, rule_hits

TOP_TRANSACTIONS = 10  # explained per alert, highest score first
TOP_TERMS = 5  # TreeSHAP terms per explained transaction


@dataclass(frozen=True)
class AlertCandidate:
    """One sending account's flagged transactions in one window. The service layer turns it
    into an `Alert` (id, time opened, threshold) and stores `explanation` by reference."""

    account_id: str
    window_start: datetime
    window_end: datetime
    counterparty_account_ids: list[str]  # the receiving accounts, first seen first
    transaction_ids: list[str]  # every flagged transaction, in time order
    score: float  # the highest among them
    velocity_rule_hits: list[str]
    explanation: AlertExplanation


def _in_time_order(frame: pd.DataFrame) -> pd.DataFrame:
    """Time order, ties by `txn_id` (the file's row index) so the order never depends on the
    frame's own."""
    order = pd.to_numeric(frame["txn_id"])
    return frame.assign(_n=order).sort_values(["at", "_n"]).drop(columns="_n")


def windows(df: pd.DataFrame) -> Iterator[tuple[datetime, datetime, pd.DataFrame]]:
    """`(start, end, transactions)` for each calendar day of `df`, earliest first."""
    for day, part in df.groupby(df["at"].dt.floor("D"), sort=True):
        start = day.to_pydatetime()
        yield start, start + timedelta(days=1), _in_time_order(part)


def score_window(
    model: AmlModel,
    frame: pd.DataFrame,
    fx: dict[str, Decimal],
    *,
    is_flagged: Callable[[float], bool],
    on_scored: Callable[[pd.DataFrame, npt.NDArray[np.float64]], None] | None = None,
    history: pd.DataFrame | None = None,
) -> list[AlertCandidate]:
    """The alert candidates of one window, by sending account. `frame` holds the whole day;
    `history` the days before it that a multi-day model reads (`model.lookback_days - 1`)."""
    frame = _in_time_order(frame)
    days = frame["at"].dt.floor("D").unique()
    if len(days) != 1:
        raise ValueError(f"a window is one calendar day, the frame has {len(days)}")
    start = days[0].to_pydatetime()
    x = inputs(
        frame,
        fx,
        graph=model.uses_graph,
        days=model.lookback_days,
        history=history,
    )
    raw_scores = model.score(x)
    if on_scored is not None:
        on_scored(x, raw_scores)
    scores = pd.Series(raw_scores, index=x.index)
    flagged = frame[[is_flagged(float(s)) for s in scores]]
    groups = {
        str(account): list(rows["txn_id"])
        for account, rows in flagged.groupby("from_account", sort=True)
    }
    if not groups:
        return []
    explained = {
        account: list(
            scores[ids]
            .sort_values(ascending=False, kind="stable")
            .index[:TOP_TRANSACTIONS]
        )
        for account, ids in groups.items()
    }
    every = [t for ids in explained.values() for t in ids]
    terms = dict(
        zip(every, model.top_contributions(x.loc[every], k=TOP_TERMS), strict=True)
    )
    return [
        AlertCandidate(
            account_id=account,
            window_start=start,
            window_end=start + timedelta(days=1),
            counterparty_account_ids=list(
                dict.fromkeys(flagged[flagged["from_account"] == account]["to_account"])
            ),
            transaction_ids=ids,
            score=float(scores[ids].max()),
            velocity_rule_hits=rule_hits(x[list(RULES)], ids),
            explanation=AlertExplanation(
                model_version=model.model_version,
                items=[
                    TransactionExplanation(
                        transaction_id=t, score=float(scores[t]), contributions=terms[t]
                    )
                    for t in explained[account]
                ],
            ),
        )
        for account, ids in groups.items()
    ]
