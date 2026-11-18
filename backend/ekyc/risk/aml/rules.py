"""#12 velocity rules (D-041): binary features of a transaction, and evidence on its alert.

Each rule looks at one account over one clock hour, `[hh:00, hh+1:00)`, of the file's naive
timestamps. An hour lies inside one 24 h window (D-040), so a rule uses only the transactions
of its window, known when the window closes, and never the label. A burst that straddles the
top of an hour is split in two: the price of a plain group-by on 5 M rows. A transfer from an
account to itself counts toward no rule.

The minimums are model constants here, not `thresholds.yaml` (which is policy configuration:
changing it changes `Decision.policy_version`). A rule is a feature and evidence, never a
trigger: T1 alerts on the #12 score alone.
"""

import pandas as pd

# Fixed once on the train part of ibmaml-hismall-split v1 (experiment log AML-B1/r01, D-041).
RAPID_FAN_OUT_MIN = 5  # distinct other accounts sent to in one hour
RAPID_FAN_IN_MIN = 3  # distinct other accounts received from in one hour
BURST_OUT_MIN = 10  # transfers sent to other accounts in one hour
PASS_THROUGH_MIN = 5  # received from others in an hour it also sends in, any order

RULES = ("RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT", "PASS_THROUGH")


def _per_hour(
    df: pd.DataFrame,
    hour: pd.Series,
    by: str,
    of: str,
    how: str = "nunique",
    look_up: str | None = None,
) -> pd.Series:
    """For each row, what a `by` account did in the row's hour: the distinct `of` accounts
    (`nunique`) or the transfers (`size`), counting only transfers between two accounts.
    The account is the row's `look_up` column, `by` unless given."""
    other = df["from_account"] != df["to_account"]
    counts = df[other].groupby([hour[other], df.loc[other, by]])[of].agg(how)
    keys = pd.MultiIndex.from_arrays([hour, df[look_up or by]])
    return counts.reindex(keys).fillna(0).set_axis(df.index)


def velocity_rules(df: pd.DataFrame) -> pd.DataFrame:
    """The `RULES` of each transaction in `df` as 0 / 1, indexed by `txn_id`, in row order.

    The rules about sending (`RAPID_FAN_OUT`, `BURST_OUT`, `PASS_THROUGH`) describe the
    transaction's sending account, `RAPID_FAN_IN` its receiving account. `df` has the columns
    of `load_hismall` (the label is not needed) and holds whole windows.
    """
    hour = df["at"].dt.floor("h")
    sent = _per_hour(df, hour, "from_account", "to_account", "size")
    received = _per_hour(
        df, hour, "to_account", "from_account", "size", look_up="from_account"
    )
    hits = {
        "RAPID_FAN_OUT": _per_hour(df, hour, "from_account", "to_account")
        >= RAPID_FAN_OUT_MIN,
        "RAPID_FAN_IN": _per_hour(df, hour, "to_account", "from_account")
        >= RAPID_FAN_IN_MIN,
        "BURST_OUT": sent >= BURST_OUT_MIN,
        "PASS_THROUGH": (received >= PASS_THROUGH_MIN) & (sent >= 1),
    }
    out = pd.DataFrame(hits).astype("int64")
    return out.set_axis(pd.Index(df["txn_id"], name="txn_id"))


def rule_hits(rules: pd.DataFrame, txn_ids: list[str]) -> list[str]:
    """The rules any of `txn_ids` hit, in `RULES` order: an alert's `velocity_rule_hits`."""
    hit = rules.loc[txn_ids].to_numpy().any(axis=0)
    return [rule for rule, h in zip(rules.columns, hit, strict=True) if h]
