"""#12 velocity rules (D-041): binary features of a transaction, and evidence on its alert.

Each rule looks at one account over one clock hour, `[hh:00, hh+1:00)`, of the file's naive
timestamps. An hour lies inside one 24 h window (D-040), so a rule uses only the transactions
of its window, known when the window closes, and never the label. A burst that straddles the
top of an hour is split in two: the price of a plain group-by on 5 M rows. A transfer from an
account to itself counts toward no rule. Amounts are US Dollar equivalents through the FX
table (`fx_v1`).

The minimums are model constants here, not `thresholds.yaml` (which is policy configuration:
changing it changes `Decision.policy_version`). A rule is a feature and evidence, never a
trigger: T1 alerts on the #12 score alone.
"""

import pandas as pd

# Fixed once on the train part of ibmaml-hismall-split v1 (experiment log AML-B1/r01, r02).
RAPID_FAN_OUT_MIN = 5  # distinct other accounts sent to in one hour
RAPID_FAN_IN_MIN = 3  # distinct other accounts received from in one hour
BURST_OUT_MIN = 10  # transfers sent to other accounts in one hour
# What it sent to others in one hour, in tenths of what it received from others, within
# [low, high]: 9 and 11 are 90% and 110%. Compared in whole cents, so it is exact.
PASS_THROUGH_TENTHS = (9, 11)

RULES = ("RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT", "PASS_THROUGH")


def _per_hour(
    df: pd.DataFrame,
    hour: pd.Series,
    by: str,
    of: str | pd.Series,
    how: str = "nunique",
    look_up: str | None = None,
) -> pd.Series:
    """For each row, what a `by` account did in the row's hour: the distinct `of` accounts
    (`nunique`), the transfers (`size`) or the total of an amount series `of` (`sum`),
    counting only transfers between two accounts. `of` is a column of `df`, or a series
    indexed like it. The account is the row's `look_up` column, `by` unless given."""
    other = df["from_account"] != df["to_account"]
    values = df[of] if isinstance(of, str) else of
    counts = values[other].groupby([hour[other], df.loc[other, by]]).agg(how)
    keys = pd.MultiIndex.from_arrays([hour, df[look_up or by]])
    return counts.reindex(keys, fill_value=0).set_axis(df.index)


def _cents(usd: pd.Series) -> pd.Series:
    """US Dollars as whole cents: integers add the same in any row order."""
    return (usd * 100).round().astype("int64")


def velocity_rules(df: pd.DataFrame, usd: pd.DataFrame) -> pd.DataFrame:
    """The `RULES` of each transaction in `df` as 0 / 1, indexed by `txn_id`, in row order.

    The rules about sending (`RAPID_FAN_OUT`, `BURST_OUT`, `PASS_THROUGH`) describe the
    transaction's sending account, `RAPID_FAN_IN` its receiving account. `PASS_THROUGH` is an
    hour in which the sending account received from other accounts and sent on 90-110% of it,
    in any order, summed in whole cents. `df` has the columns of `load_hismall` (the label is
    not needed) and holds whole windows. `usd` is `fx.usd_amounts(df, fx)`, computed once by
    the caller and shared with `window_features`.
    """
    hour = df["at"].dt.floor("h")
    sent = _per_hour(df, hour, "from_account", _cents(usd["paid_usd"]), "sum")
    received = _per_hour(
        df,
        hour,
        "to_account",
        _cents(usd["received_usd"]),
        "sum",
        look_up="from_account",
    )
    low, high = PASS_THROUGH_TENTHS
    hits = {
        "RAPID_FAN_OUT": _per_hour(df, hour, "from_account", "to_account")
        >= RAPID_FAN_OUT_MIN,
        "RAPID_FAN_IN": _per_hour(df, hour, "to_account", "from_account")
        >= RAPID_FAN_IN_MIN,
        "BURST_OUT": _per_hour(df, hour, "from_account", "to_account", "size")
        >= BURST_OUT_MIN,
        "PASS_THROUGH": (received > 0)
        & (low * received <= 10 * sent)
        & (10 * sent <= high * received),
    }
    out = pd.DataFrame(hits).astype("int64")
    return out.set_axis(pd.Index(df["txn_id"], name="txn_id"))


def rule_hits(rules: pd.DataFrame, txn_ids: list[str]) -> list[str]:
    """The rules any of `txn_ids` hit, in `RULES` order: an alert's `velocity_rule_hits`."""
    hit = rules.loc[txn_ids].to_numpy().any(axis=0)
    return [rule for rule, h in zip(rules.columns, hit, strict=True) if h]
