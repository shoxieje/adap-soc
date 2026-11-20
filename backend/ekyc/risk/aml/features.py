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
differ, `n_payment_formats` the distinct payment formats it sent or received in, and `out_amount_*` / `in_amount_*` the sum, mean and max in US Dollars of what it
sent (the paid amounts) / received (the received amounts). An account with nothing on one
side gets 0 there, never NaN. `amount_usd_equiv` is what the transaction itself paid. Every
`*_usd_equiv` is a float through the FX table, a model input only, never quoted as money.
`payment_format_*` is the transaction's own format, one 0 / 1 column per `PAYMENT_FORMATS`.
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
    "n_payment_formats",
    "out_amount_sum_usd_equiv",
    "out_amount_mean_usd_equiv",
    "out_amount_max_usd_equiv",
    "in_amount_sum_usd_equiv",
    "in_amount_mean_usd_equiv",
    "in_amount_max_usd_equiv",
)
AMOUNTS = ("sum", "mean", "max")
# The seven formats of IBM AML HI-Small, name in the file -> the suffix of its flag column.
PAYMENT_FORMATS = {
    "ACH": "ach",
    "Bitcoin": "bitcoin",
    "Cash": "cash",
    "Cheque": "cheque",
    "Credit Card": "credit_card",
    "Reinvestment": "reinvestment",
    "Wire": "wire",
}
SIDES = ("from", "to")
FEATURES: tuple[str, ...] = (
    *(f"{side}_{name}" for side in SIDES for name in ACCOUNT_FEATURES),
    "amount_usd_equiv",  # what the transaction paid, in US Dollars
    *(f"payment_format_{flag}" for flag in PAYMENT_FORMATS.values()),
)
KEYS = ["window", "account"]


def _legs(df: pd.DataFrame, usd: pd.DataFrame) -> pd.DataFrame:
    """Each transaction twice: as its sender sees it (what it paid) and as its receiver sees
    it (what it received), each amount in US Dollars."""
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
            "format": df["payment_format"].astype(str),
            "txn_id": df["txn_id"],
            "cross": cross,
            "usd": usd["paid_usd"],
            "sent": True,
        }
    )
    received = sent.assign(
        account=df["to_account"],
        counterparty=df["from_account"],
        currency=received_in,
        usd=usd["received_usd"],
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
            | {f"{side}_amount_{a}_usd_equiv": ("usd", a) for a in AMOUNTS}
        )
        for side, sent in (("out", True), ("in", False))
    }
    both = legs.groupby(KEYS).agg(
        n_counterparties=("counterparty", "nunique"),
        n_currencies=("currency", "nunique"),
        n_payment_formats=("format", "nunique"),
    )
    # a self-transfer gives its account two legs but is one transaction
    txns = (
        legs.drop_duplicates(["account", "txn_id"])
        .groupby(KEYS)
        .agg(n_txns=("txn_id", "size"), cross_currency_share=("cross", "mean"))
    )
    stats = both.join([one_way["out"], one_way["in"], txns]).fillna(0)
    shares = {
        c for c in ACCOUNT_FEATURES if c == "cross_currency_share" or "_usd_" in c
    }
    dtypes = {c: "float64" if c in shares else "int64" for c in ACCOUNT_FEATURES}
    return stats[list(ACCOUNT_FEATURES)].astype(dtypes)


def window_features(df: pd.DataFrame, usd: pd.DataFrame) -> pd.DataFrame:
    """The `FEATURES` of each transaction in `df`, indexed by `txn_id`, in `df`'s row order.

    `df` has the columns of `load_hismall` (the label is not needed) and holds whole windows:
    a window cut short gives features of the part it holds. `usd` is `fx.usd_amounts(df, fx)`
    (`fx.load_fx()` for `fx_v1`), computed once by the caller and shared with
    `velocity_rules`; a currency missing from the table raised there.
    """
    stats = _account_stats(_legs(df, usd))
    window = df["at"].dt.floor("D")
    sides = [
        stats.reindex(pd.MultiIndex.from_arrays([window, df[f"{side}_account"]]))
        .set_axis(pd.Index(df["txn_id"], name="txn_id"))
        .add_prefix(f"{side}_")
        for side in SIDES
    ]
    txn = (
        usd["paid_usd"]
        .set_axis(pd.Index(df["txn_id"], name="txn_id"))
        .rename("amount_usd_equiv")
    )
    unknown = set(df["payment_format"].astype(str)) - PAYMENT_FORMATS.keys()
    if unknown:
        raise ValueError(f"payment format not in PAYMENT_FORMATS: {sorted(unknown)}")
    fmt = df["payment_format"].astype(str).to_numpy()
    flags = pd.DataFrame(
        {
            f"payment_format_{flag}": (fmt == name).astype("int64")
            for name, flag in PAYMENT_FORMATS.items()
        },
        index=pd.Index(df["txn_id"], name="txn_id"),
    )
    return pd.concat([*sides, txn, flags], axis=1)
