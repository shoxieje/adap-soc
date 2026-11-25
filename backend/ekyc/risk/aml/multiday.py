"""#12 multi-day account features: what an account did over the last `days` calendar days.

The one-day features (`features.window_features`, D-040) see only the transaction's own day, so
laundering spread over several days (a cycle closed on day 3, a mule that receives on Monday
and pays out on Wednesday) looks like ordinary traffic. Here a transaction on day `d` gets, for
its sending and its receiving account, the totals over `[d - (days - 1), d + 1)`: its own day
and the `days - 1` days before it, all of it known when day `d` closes (the same scoring moment
as D-040), none of it from a later day. The label is never read.

Per side (`from_`, `to_`) and window, with the suffix `_<days>d`:
`out_degree` / `in_degree` (transactions sent / received), `fan_out` / `fan_in` (distinct
accounts sent to / received from), `n_counterparties` (distinct either way), `active_days`
(days with at least one transaction), `out_amount_sum_usd_equiv` / `in_amount_sum_usd_equiv`,
`pass_through_ratio` (min(out, in) / max(out, in) of the sums, 0 when both are 0: money that
comes in and goes on) and `out_burst_share` (the day's own sent sum over the window's: an
account quiet for days that suddenly pays out). A transfer to oneself is no edge and counts
nowhere here (the one-day features still count it; they serve the pinned r02 as they are).

Training and replay get the same numbers: rows of day `d` depend only on the rows of the window,
so `multiday_features(whole_file)` and `multiday_features(one_day, history=the days before)` agree
row for row. A day whose window reaches before the first row of `target` and `history` is cut
short; the caller decides whether to fit on such days (`full_window_days`).
"""

from datetime import date, timedelta

import numpy as np
import pandas as pd

from ekyc.risk.aml.features import SIDES

NAMES = (
    "out_degree",
    "in_degree",
    "fan_out",
    "fan_in",
    "n_counterparties",
    "active_days",
    "out_amount_sum_usd_equiv",
    "in_amount_sum_usd_equiv",
    "pass_through_ratio",
    "out_burst_share",
)
_COLUMNS = ["at", "from_account", "to_account", "txn_id"]


def multiday_columns(days: int) -> tuple[str, ...]:
    return tuple(f"{side}_{name}_{days}d" for side in SIDES for name in NAMES)


def _legs(df: pd.DataFrame, usd: pd.DataFrame) -> pd.DataFrame:
    """Each transfer between two different accounts twice: as sent and as received."""
    keep = (df["from_account"].astype(str) != df["to_account"].astype(str)).to_numpy()
    day = df["at"].dt.floor("D").to_numpy()[keep]
    frm = df["from_account"].astype(str).to_numpy()[keep]
    to = df["to_account"].astype(str).to_numpy()[keep]
    sent = pd.DataFrame(
        {
            "day": day,
            "account": frm,
            "counterparty": to,
            "usd": usd["paid_usd"].to_numpy()[keep],
            "sent": True,
        }
    )
    received = pd.DataFrame(
        {
            "day": day,
            "account": to,
            "counterparty": frm,
            "usd": usd["received_usd"].to_numpy()[keep],
            "sent": False,
        }
    )
    return pd.concat([sent, received], ignore_index=True)


def _window_stats(
    legs: pd.DataFrame, day: pd.Timestamp, accounts: np.ndarray
) -> pd.DataFrame:
    """One row per account in `accounts`: the `NAMES` over the window that ends with `day`."""
    w = legs[legs["account"].isin(accounts)]
    out = w[w["sent"]].groupby("account")
    inn = w[~w["sent"]].groupby("account")
    both = w.groupby("account")
    own = w[w["sent"] & (w["day"] == day)].groupby("account")["usd"].sum()
    stats = pd.DataFrame(index=pd.Index(accounts, name="account"))
    stats["out_degree"] = out.size()
    stats["in_degree"] = inn.size()
    stats["fan_out"] = out["counterparty"].nunique()
    stats["fan_in"] = inn["counterparty"].nunique()
    stats["n_counterparties"] = both["counterparty"].nunique()
    stats["active_days"] = both["day"].nunique()
    stats["out_amount_sum_usd_equiv"] = out["usd"].sum()
    stats["in_amount_sum_usd_equiv"] = inn["usd"].sum()
    stats = stats.fillna(0.0)
    lo = np.minimum(stats["out_amount_sum_usd_equiv"], stats["in_amount_sum_usd_equiv"])
    hi = np.maximum(stats["out_amount_sum_usd_equiv"], stats["in_amount_sum_usd_equiv"])
    stats["pass_through_ratio"] = np.where(hi > 0, lo / np.where(hi > 0, hi, 1.0), 0.0)
    sent_sum = stats["out_amount_sum_usd_equiv"]
    own_sum = own.reindex(stats.index).fillna(0.0)
    stats["out_burst_share"] = np.where(
        sent_sum > 0, own_sum / np.where(sent_sum > 0, sent_sum, 1.0), 0.0
    )
    return stats[list(NAMES)].astype("float64")


def multiday_features(
    target: pd.DataFrame,
    target_usd: pd.DataFrame,
    *,
    days: int,
    history: pd.DataFrame | None = None,
    history_usd: pd.DataFrame | None = None,
) -> pd.DataFrame:
    """`multiday_columns(days)` of each row of `target`, indexed by `txn_id`, in its order.

    `target` and `history` have the columns of `load_hismall` (the label is not read);
    `*_usd` are their `fx.usd_amounts`. `history` holds rows strictly before `target`'s first
    day; only its last `days - 1` days are used.
    """
    if days < 1:
        raise ValueError(f"days must be at least 1, got {days}")
    first = target["at"].min().floor("D")
    frames, usds = [target[_COLUMNS]], [target_usd]
    if history is not None and len(history):
        if history_usd is None:
            raise ValueError("history needs its history_usd")
        if (history["at"] >= first).any():
            raise ValueError("history must end before the first day of target")
        recent = (history["at"] >= first - pd.Timedelta(days=days - 1)).to_numpy()
        frames.insert(0, history.loc[recent, _COLUMNS])
        usds.insert(0, history_usd.loc[recent])
    legs = _legs(
        pd.concat(frames, ignore_index=True), pd.concat(usds, ignore_index=True)
    )

    target_day = target["at"].dt.floor("D")
    parts = []
    for day in sorted(target_day.unique()):
        day = pd.Timestamp(day)
        rows = target[(target_day == day).to_numpy()]
        accounts = pd.unique(
            np.concatenate(
                [rows["from_account"].astype(str), rows["to_account"].astype(str)]
            )
        )
        window = legs[
            (legs["day"] > day - pd.Timedelta(days=days)) & (legs["day"] <= day)
        ]
        stats = _window_stats(window, day, accounts)
        sides = [
            stats.reindex(rows[f"{side}_account"].astype(str).to_numpy())
            .set_axis(pd.Index(rows["txn_id"], name="txn_id"))
            .add_prefix(f"{side}_")
            .add_suffix(f"_{days}d")
            for side in SIDES
        ]
        parts.append(pd.concat(sides, axis=1))
    out = (
        pd.concat(parts)
        if parts
        else pd.DataFrame(columns=list(multiday_columns(days)))
    )
    return out.reindex(pd.Index(target["txn_id"], name="txn_id"))[
        list(multiday_columns(days))
    ]


def full_window_days(df: pd.DataFrame, days: int) -> list[date]:
    """The days of `df` whose `days`-day window lies inside `df` (the ones to fit on)."""
    all_days = sorted({d.date() for d in df["at"].dt.floor("D")})
    if not all_days:
        return []
    start = all_days[0] + timedelta(days=days - 1)
    return [d for d in all_days if d >= start]
