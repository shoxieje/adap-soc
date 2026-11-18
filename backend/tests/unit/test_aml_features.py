"""#12 window features (data.md §5): per account per 24 h window, scored at the window's close.

The worked example, loaded through `load_hismall` like the real file. Four synthetic accounts:
`010/A` and `10/A` are two accounts (banks are ids, a leading zero is kept), `020/C`, `030/D`.

    txn  at                 from    to      paid in    received in
    0    2022-09-01 08:00   010/A   020/C   US Dollar  US Dollar
    1    2022-09-01 09:00   010/A   020/C   US Dollar  US Dollar
    2    2022-09-01 10:00   010/A   030/D   US Dollar  Euro
    3    2022-09-01 11:00   10/A    020/C   Euro       Euro
    4    2022-09-01 23:59   030/D   010/A   Euro       Euro
    5    2022-09-02 00:00   010/A   10/A    US Dollar  US Dollar

Counted by hand, window 1 Sep: `010/A` sent 3 (to C twice, D once), received 1 (from D),
4 transactions, 2 counterparties, paid in US Dollar and received Euro (2 currencies), 1 of its 4
transactions crosses currencies. `020/C` received 3 from 2 senders. `030/D` received 1 and sent
1, both touching it in Euro, 1 of 2 cross-currency. Window 2 Sep holds only txn 5.
"""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.features import FEATURES, window_features

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
Row = tuple[str, str, str, str, str, int]  # at, from, to, paid in, received in, label
ROWS: list[Row] = [
    ("2022/09/01 08:00", "010/A", "020/C", "US Dollar", "US Dollar", 0),
    ("2022/09/01 09:00", "010/A", "020/C", "US Dollar", "US Dollar", 0),
    ("2022/09/01 10:00", "010/A", "030/D", "US Dollar", "Euro", 1),
    ("2022/09/01 11:00", "10/A", "020/C", "Euro", "Euro", 0),
    ("2022/09/01 23:59", "030/D", "010/A", "Euro", "Euro", 1),
    ("2022/09/02 00:00", "010/A", "10/A", "US Dollar", "US Dollar", 0),
]


def _load(rows: list[Row]) -> pd.DataFrame:
    lines = [HEADER]
    for at, src, dst, paid_in, received_in, label in rows:
        (fb, fa), (tb, ta) = src.split("/"), dst.split("/")
        lines.append(
            f"{at},{fb},{fa},{tb},{ta},1.00,{received_in},1.00,{paid_in},Wire,{label}"
        )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def _features() -> pd.DataFrame:
    return window_features(_load(ROWS))


def test_fan_out_and_out_degree_of_a_sender() -> None:
    f = _features()
    assert (f.loc["0", "from_out_degree"], f.loc["0", "from_fan_out"]) == (3, 2)
    # 23:59 closes 1 Sep, 00:00 opens 2 Sep: txn 5 sees only itself
    assert (f.loc["5", "from_out_degree"], f.loc["5", "from_fan_out"]) == (1, 1)


def test_fan_in_and_in_degree_of_a_receiver_keep_leading_zero_banks_apart() -> None:
    f = _features()
    # C received from 010/A twice and from 10/A once: two senders, not one
    assert (f.loc["3", "to_in_degree"], f.loc["3", "to_fan_in"]) == (3, 2)
    assert f.loc["4", "to_in_degree"] == 1  # 010/A received from D only


def test_a_repeated_pair_gives_fewer_counterparties_than_transactions() -> None:
    f = _features()
    assert (f.loc["0", "from_n_txns"], f.loc["0", "from_n_counterparties"]) == (4, 2)
    assert (f.loc["0", "to_n_txns"], f.loc["0", "to_n_counterparties"]) == (3, 2)


def test_currencies_and_cross_currency_share() -> None:
    f = _features()
    assert f.loc["0", "from_n_currencies"] == 2
    assert f.loc["0", "from_cross_currency_share"] == 0.25
    assert f.loc["2", "to_n_currencies"] == 1
    assert f.loc["2", "to_cross_currency_share"] == 0.5
    assert f.loc["3", "from_cross_currency_share"] == 0.0


ACCOUNTS = ["010/A", "10/A", "020/C", "030/D"]
CURRENCIES = ["US Dollar", "Euro", "Yuan"]
rows_strategy = st.lists(
    st.tuples(
        st.integers(0, 3 * 24 * 60 - 1).map(
            lambda m: (datetime(2022, 9, 1) + timedelta(minutes=m)).strftime(
                "%Y/%m/%d %H:%M"
            )
        ),
        st.sampled_from(ACCOUNTS),
        st.sampled_from(ACCOUNTS),
        st.sampled_from(CURRENCIES),
        st.sampled_from(CURRENCIES),
        st.integers(0, 1),
    ),
    min_size=1,
    max_size=25,
)


@settings(max_examples=60, deadline=None)
@given(rows=rows_strategy, cutoff_day=st.integers(2, 3))
def test_no_look_ahead_later_windows_never_change_earlier_features(
    rows: list[Row], cutoff_day: int
) -> None:
    df = _load(rows)
    full = window_features(df)
    earlier = df[df["at"] < datetime(2022, 9, cutoff_day)]
    pd.testing.assert_frame_equal(
        window_features(earlier), full.loc[list(earlier["txn_id"])]
    )


def test_features_never_read_the_label() -> None:
    df = _load(ROWS)
    f = window_features(df)
    flipped = df.assign(is_laundering=1 - df["is_laundering"])
    pd.testing.assert_frame_equal(window_features(flipped), f)
    pd.testing.assert_frame_equal(window_features(df.drop(columns="is_laundering")), f)


def test_row_order_does_not_change_the_features() -> None:
    df = _load(ROWS)
    shuffled = df.sample(frac=1, random_state=7)
    pd.testing.assert_frame_equal(
        window_features(shuffled).loc[list(df["txn_id"])], window_features(df)
    )


def test_window_by_window_as_replay_equals_the_whole_frame_as_training() -> None:
    df = _load(ROWS)
    by_window = pd.concat(
        window_features(w) for _, w in df.groupby(df["at"].dt.floor("D"))
    )
    pd.testing.assert_frame_equal(by_window, window_features(df))


def test_an_account_that_only_receives_has_zeros_not_nan() -> None:
    f = _features()
    assert list(f.columns) == list(FEATURES)
    assert list(f.index) == [str(i) for i in range(len(ROWS))]
    assert (f.loc["0", "to_out_degree"], f.loc["0", "to_fan_out"]) == (0, 0)
    assert (f.loc["3", "from_in_degree"], f.loc["3", "from_fan_in"]) == (0, 0)
    assert not f.isna().to_numpy().any()
