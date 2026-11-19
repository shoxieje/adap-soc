"""#12 window features (data.md §5): per account per 24 h window, scored at the window's close.

A window is one calendar day of the file's naive timestamps, `[00:00, 24:00)`, the same
midnights as the frozen split, so no window straddles two parts. A transaction's features
describe its sending and its receiving account over the transaction's whole window, all of
it known when the window closes and none of it from a later window: the frame can be the whole
file (training) or one window at a time (replay), and every row gets the same numbers. The
label is never read. Accounts are the `<bank>/<account>` strings of `load_hismall`, used as
they are, so `010/A` and `10/A` stay two accounts.

Per account and window: `out_degree` / `in_degree` count the transactions it sent / received,
`fan_out` / `fan_in` the distinct accounts it sent to / received from, `n_counterparties` the
distinct accounts on the other side either way, `n_txns` its transactions (a self-transfer
counts once), `n_currencies` the distinct currencies it paid in or received in, and
`cross_currency_share` the share of its transactions whose paid and received currencies
differ. An account with nothing on one side gets 0 there, never NaN.
"""

import pandas as pd

ACCOUNT_FEATURES = (
    "out_degree",
    "in_degree",
    "fan_out",
    "fan_in",
    "n_counterparties",
    "n_txns",
    "n_currencies",
    "cross_currency_share",
)
SIDES = ("from", "to")
FEATURES: tuple[str, ...] = tuple(
    f"{side}_{name}" for side in SIDES for name in ACCOUNT_FEATURES
)
KEYS = ["window", "account"]


def _legs(df: pd.DataFrame) -> pd.DataFrame:
    """Each transaction twice: as its sender sees it and as its receiver sees it."""
    window = df["at"].dt.floor("D")
    paid_in = df["payment_currency"].astype(str)
    received_in = df["receiving_currency"].astype(str)
    cross = paid_in != received_in
    sent = pd.DataFrame(
        {
            "window": window,
            "account": df["from_account"],
            "counterparty": df["to_account"],
            "currency": paid_in,
            "txn_id": df["txn_id"],
            "cross": cross,
            "sent": True,
        }
    )
    received = sent.assign(
        account=df["to_account"],
        counterparty=df["from_account"],
        currency=received_in,
        sent=False,
    )
    return pd.concat([sent, received], ignore_index=True)


def _account_stats(legs: pd.DataFrame) -> pd.DataFrame:
    """One row per (window, account), the columns of `ACCOUNT_FEATURES`."""
    one_way = {
        side: legs[legs["sent"] == sent]
        .groupby(KEYS)
        .agg(
            **{
                f"{side}_degree": ("txn_id", "size"),
                f"fan_{side}": ("counterparty", "nunique"),
            }
        )
        for side, sent in (("out", True), ("in", False))
    }
    both = legs.groupby(KEYS).agg(
        n_counterparties=("counterparty", "nunique"),
        n_currencies=("currency", "nunique"),
    )
    # a self-transfer gives its account two legs but is one transaction
    txns = (
        legs.drop_duplicates(["account", "txn_id"])
        .groupby(KEYS)
        .agg(n_txns=("txn_id", "size"), cross_currency_share=("cross", "mean"))
    )
    stats = both.join([one_way["out"], one_way["in"], txns]).fillna(0)
    counts = [c for c in ACCOUNT_FEATURES if c != "cross_currency_share"]
    return stats.astype(dict.fromkeys(counts, "int64")).astype(
        {"cross_currency_share": "float64"}
    )[list(ACCOUNT_FEATURES)]


def window_features(df: pd.DataFrame) -> pd.DataFrame:
    """The `FEATURES` of each transaction in `df`, indexed by `txn_id`, in `df`'s row order.

    `df` has the columns of `load_hismall` (the label is not needed) and holds whole windows:
    a window cut short gives features of the part it holds.
    """
    stats = _account_stats(_legs(df))
    window = df["at"].dt.floor("D")
    sides = [
        stats.reindex(pd.MultiIndex.from_arrays([window, df[f"{side}_account"]]))
        .set_axis(pd.Index(df["txn_id"], name="txn_id"))
        .add_prefix(f"{side}_")
        for side in SIDES
    ]
    return pd.concat(sides, axis=1)
