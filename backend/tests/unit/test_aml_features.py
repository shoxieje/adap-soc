"""#12 window features (data.md §5): per account per 24 h window, scored at the window's close.

The worked example, loaded through `load_hismall` like the real file. Four synthetic accounts:
`010/A` and `10/A` are two accounts (banks are ids, a leading zero is kept), `020/C`, `030/D`.

    txn  at                 from    to      paid               received           USD
    0    2022-09-01 08:00   010/A   020/C   100.00 US Dollar   100.00 US Dollar    100
    1    2022-09-01 09:00   010/A   020/C   200.00 US Dollar   200.00 US Dollar    200
    2    2022-09-01 10:00   010/A   030/D   1000.00 US Dollar  853.40 Euro        1000
    3    2022-09-01 11:00   10/A    020/C   85.34 Euro         85.34 Euro          100
    4    2022-09-01 23:59   030/D   010/A   426.70 Euro        426.70 Euro         500
    5    2022-09-02 00:00   010/A   10/A    50.00 US Dollar    50.00 US Dollar      50

Amounts turn into US Dollars at the test's table: 0.8534 Euro per US Dollar.

Counted by hand, window 1 Sep: `010/A` sent 3 (to C twice, D once), received 1 (from D),
4 transactions, 2 counterparties, paid in US Dollar and received Euro (2 currencies), 1 of its 4
transactions crosses currencies. `020/C` received 3 from 2 senders. `030/D` received 1 and sent
1, both touching it in Euro, 1 of 2 cross-currency. Window 2 Sep holds only txn 5.
"""

import tempfile
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.features import FEATURES, PAYMENT_FORMATS, window_features
from ekyc.risk.aml.fx import usd_amounts

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
# at, from, to, paid, paid in, received, received in, label
Row = tuple[str, str, str, str, str, str, str, int]
ROWS: list[Row] = [
    (
        "2022/09/01 08:00",
        "010/A",
        "020/C",
        "100.00",
        "US Dollar",
        "100.00",
        "US Dollar",
        0,
    ),
    (
        "2022/09/01 09:00",
        "010/A",
        "020/C",
        "200.00",
        "US Dollar",
        "200.00",
        "US Dollar",
        0,
    ),
    ("2022/09/01 10:00", "010/A", "030/D", "1000.00", "US Dollar", "853.40", "Euro", 1),
    ("2022/09/01 11:00", "10/A", "020/C", "85.34", "Euro", "85.34", "Euro", 0),
    ("2022/09/01 23:59", "030/D", "010/A", "426.70", "Euro", "426.70", "Euro", 1),
    (
        "2022/09/02 00:00",
        "010/A",
        "10/A",
        "50.00",
        "US Dollar",
        "50.00",
        "US Dollar",
        0,
    ),
]
# a format per row of ROWS that gives `010/A` 3 formats on 1 Sep and txn 5 a new window
MIXED_FORMATS = ["ACH", "ACH", "Cheque", "Wire", "Cash", "ACH"]
FX = {
    "US Dollar": Decimal("1"),
    "Euro": Decimal("0.8534"),
    "Yuan": Decimal("6.6976"),
}


def _wf(df: pd.DataFrame) -> pd.DataFrame:
    return window_features(df, usd_amounts(df, FX))


def _load(rows: list[Row], formats: list[str] | None = None) -> pd.DataFrame:
    lines = [HEADER]
    formats = formats or ["Wire"] * len(rows)
    for (at, src, dst, paid, paid_in, received, received_in, label), fmt in zip(
        rows, formats, strict=True
    ):
        (fb, fa), (tb, ta) = src.split("/"), dst.split("/")
        lines.append(
            f"{at},{fb},{fa},{tb},{ta},{received},{received_in},{paid},{paid_in},"
            f"{fmt},{label}"
        )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def _features() -> pd.DataFrame:
    return _wf(_load(ROWS))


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
AMOUNTS = ["0.01", "1.00", "9500.00", "123456.78"]
rows_strategy = st.lists(
    st.tuples(
        st.integers(0, 3 * 24 * 60 - 1).map(
            lambda m: (datetime(2022, 9, 1) + timedelta(minutes=m)).strftime(
                "%Y/%m/%d %H:%M"
            )
        ),
        st.sampled_from(ACCOUNTS),
        st.sampled_from(ACCOUNTS),
        st.sampled_from(AMOUNTS),
        st.sampled_from(CURRENCIES),
        st.sampled_from(AMOUNTS),
        st.sampled_from(CURRENCIES),
        st.integers(0, 1),
    ),
    min_size=1,
    max_size=25,
)
# each drawn row with a drawn payment format, so the format columns vary too
rows_with_formats = rows_strategy.flatmap(
    lambda rows: st.tuples(
        st.just(rows),
        st.lists(
            st.sampled_from(list(PAYMENT_FORMATS)),
            min_size=len(rows),
            max_size=len(rows),
        ),
    )
)


@settings(max_examples=60, deadline=None)
@given(drawn=rows_with_formats, cutoff_day=st.integers(2, 3))
def test_no_look_ahead_later_windows_never_change_earlier_features(
    drawn: tuple[list[Row], list[str]], cutoff_day: int
) -> None:
    df = _load(*drawn)
    full = _wf(df)
    earlier = df[df["at"] < datetime(2022, 9, cutoff_day)]
    pd.testing.assert_frame_equal(_wf(earlier), full.loc[list(earlier["txn_id"])])


def test_features_never_read_the_label() -> None:
    df = _load(ROWS)
    f = _wf(df)
    flipped = df.assign(is_laundering=1 - df["is_laundering"])
    pd.testing.assert_frame_equal(_wf(flipped), f)
    pd.testing.assert_frame_equal(_wf(df.drop(columns="is_laundering")), f)


def test_row_order_does_not_change_the_features() -> None:
    df = _load(ROWS, MIXED_FORMATS)
    shuffled = df.sample(frac=1, random_state=7)
    pd.testing.assert_frame_equal(_wf(shuffled).loc[list(df["txn_id"])], _wf(df))


def test_window_by_window_as_replay_equals_the_whole_frame_as_training() -> None:
    df = _load(ROWS, MIXED_FORMATS)
    by_window = pd.concat(_wf(w) for _, w in df.groupby(df["at"].dt.floor("D")))
    pd.testing.assert_frame_equal(by_window, _wf(df))


def test_an_account_that_only_receives_has_zeros_not_nan() -> None:
    f = _features()
    assert list(f.columns) == list(FEATURES) and len(FEATURES) == 38
    assert list(f.index) == [str(i) for i in range(len(ROWS))]
    assert (f.loc["0", "to_out_degree"], f.loc["0", "to_fan_out"]) == (0, 0)
    assert (f.loc["3", "from_in_degree"], f.loc["3", "from_fan_in"]) == (0, 0)
    assert not f.isna().to_numpy().any()


def test_amount_usd_equiv_is_what_the_transaction_paid_in_us_dollars() -> None:
    usd = _features()["amount_usd_equiv"].tolist()
    assert usd == pytest.approx([100.0, 200.0, 1000.0, 100.0, 500.0, 50.0], rel=1e-12)


def test_what_the_sender_sent_in_its_window_in_us_dollars() -> None:
    f = _features()
    # 010/A on 1 Sep paid 100, 200 and 1000 US Dollars
    out = [f"from_out_amount_{s}_usd_equiv" for s in ("sum", "mean", "max")]
    assert list(f.loc["0", out]) == pytest.approx([1300.0, 1300.0 / 3, 1000.0])
    assert list(f.loc["3", out]) == pytest.approx([100.0, 100.0, 100.0])  # 10/A
    to_out = [c.replace("from_", "to_", 1) for c in out]
    assert list(f.loc["0", to_out]) == [0.0, 0.0, 0.0]  # C never sent


def test_what_the_receiver_received_counts_the_received_amounts() -> None:
    # R is paid 1000 US Dollars that arrive as 900 Euro (900 / 0.8534 = 1054.605 USD), then
    # 100 US Dollars: received amounts, not paid ones, or the sum would be 1100
    rows: list[Row] = [
        (
            "2022/09/01 08:00",
            "010/A",
            "020/R",
            "1000.00",
            "US Dollar",
            "900.00",
            "Euro",
            0,
        ),
        (
            "2022/09/01 09:00",
            "030/B",
            "020/R",
            "100.00",
            "US Dollar",
            "100.00",
            "US Dollar",
            0,
        ),
    ]
    f = _wf(_load(rows))
    in_ = [f"to_in_amount_{s}_usd_equiv" for s in ("sum", "mean", "max")]
    euro = 900 / 0.8534
    assert list(f.loc["0", in_]) == pytest.approx([euro + 100, (euro + 100) / 2, euro])
    from_in = [c.replace("to_", "from_", 1) for c in in_]
    assert list(f.loc["0", from_in]) == [0.0, 0.0, 0.0]  # A received nothing


def test_a_currency_missing_from_the_fx_table_is_an_error_never_a_nan_feature() -> None:
    rows = [
        (*ROWS[0][:4], "Rupee", *ROWS[0][5:])
    ]  # paid in a currency FX does not hold
    with pytest.raises(ValueError, match="not in the FX table: Rupee"):
        _wf(_load(rows))


def test_each_transaction_is_flagged_with_its_own_payment_format() -> None:
    formats = ["ACH", "Cheque", "Credit Card", "Bitcoin", "Reinvestment", "Cash"]
    f = _wf(_load(ROWS, formats))
    flags = f[[f"payment_format_{k}" for k in PAYMENT_FORMATS.values()]]
    assert (flags.sum(axis=1) == 1).all()
    assert flags.loc["0", "payment_format_ach"] == 1
    assert flags.loc["2", "payment_format_credit_card"] == 1
    assert flags.loc["4", "payment_format_reinvestment"] == 1
    assert flags.loc["5", "payment_format_cash"] == 1
    assert flags.loc["5", "payment_format_wire"] == 0


def test_how_many_payment_formats_an_account_used_in_its_window() -> None:
    # 010/A on 1 Sep: sent by ACH, ACH, Cheque and received by Cash = 3 formats
    f = _wf(_load(ROWS, MIXED_FORMATS))
    assert f.loc["0", "from_n_payment_formats"] == 3
    assert f.loc["0", "to_n_payment_formats"] == 2  # C: ACH twice, Wire
    assert f.loc["5", "from_n_payment_formats"] == 1  # a new window


def test_a_payment_format_outside_the_known_seven_is_an_error() -> None:
    with pytest.raises(ValueError, match=r"not in PAYMENT_FORMATS: \['Barter'\]"):
        _wf(_load(ROWS, ["Barter"] + ["Wire"] * 5))
