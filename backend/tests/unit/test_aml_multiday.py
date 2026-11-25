"""#12 multi-day features: hand-counted windows, and training = replay (whole file vs one day
with its history).

    txn  at                from  to   USD
    0    2022-09-01 10:00  A     B    100
    1    2022-09-02 10:00  B     C     95   B passes A's money on, a day later
    2    2022-09-03 09:00  C     A     90   the cycle A -> B -> C -> A closes on day 3
    3    2022-09-03 12:00  A     D     10
    4    2022-09-03 13:00  D     D      5   a transfer to oneself: counts nowhere
    5    2022-09-04 08:00  B     D     20
"""

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.risk.aml.multiday import full_window_days, multiday_columns, multiday_features

ROWS = [
    ("2022-09-01 10:00", "A", "B", 100.0),
    ("2022-09-02 10:00", "B", "C", 95.0),
    ("2022-09-03 09:00", "C", "A", 90.0),
    ("2022-09-03 12:00", "A", "D", 10.0),
    ("2022-09-03 13:00", "D", "D", 5.0),
    ("2022-09-04 08:00", "B", "D", 20.0),
]


def _frame(
    rows: list[tuple[str, str, str, float]], first_id: int = 0
) -> tuple[pd.DataFrame, pd.DataFrame]:
    df = pd.DataFrame(
        {
            "at": pd.to_datetime([r[0] for r in rows]),
            "from_account": [r[1] for r in rows],
            "to_account": [r[2] for r in rows],
            "txn_id": list(range(first_id, first_id + len(rows))),
        }
    )
    usd = pd.DataFrame(
        {"paid_usd": [r[3] for r in rows], "received_usd": [r[3] for r in rows]}
    )
    return df, usd


def test_three_day_window_sees_the_cycle_close() -> None:
    df, usd = _frame(ROWS)
    f = multiday_features(df, usd, days=3)
    closing = f.loc[2]  # C -> A on day 3
    # A over 1-3 Sep: sent to B (100) and D (10), received from C (90)
    assert closing["to_out_degree_3d"] == 2
    assert closing["to_in_degree_3d"] == 1
    assert closing["to_n_counterparties_3d"] == 3
    assert closing["to_active_days_3d"] == 2  # 1 and 3 Sep
    assert closing["to_pass_through_ratio_3d"] == pytest.approx(90 / 110)
    # C over 1-3 Sep: received 95 on 2 Sep, paid 90 on 3 Sep: a mule passing money on
    assert closing["from_pass_through_ratio_3d"] == pytest.approx(90 / 95)
    assert closing["from_out_burst_share_3d"] == pytest.approx(1.0)


def test_window_drops_days_older_than_its_length() -> None:
    df, usd = _frame(ROWS)
    f = multiday_features(df, usd, days=3)
    late = f.loc[5]  # B -> D on 4 Sep: B's window is 2-4 Sep, A -> B on 1 Sep is out
    assert late["from_in_degree_3d"] == 0
    assert late["from_out_degree_3d"] == 2
    assert late["from_out_amount_sum_usd_equiv_3d"] == pytest.approx(115.0)
    assert late["from_out_burst_share_3d"] == pytest.approx(20 / 115)


def test_a_transfer_to_oneself_counts_nowhere() -> None:
    df, usd = _frame(ROWS)
    f = multiday_features(df, usd, days=3)
    own = f.loc[4]  # D -> D
    assert own["from_out_degree_3d"] == 0
    assert own["from_in_degree_3d"] == 1  # A -> D only
    assert own["from_n_counterparties_3d"] == 1


def test_columns_and_row_order() -> None:
    df, usd = _frame(ROWS)
    f = multiday_features(df.iloc[::-1], usd.iloc[::-1], days=5)
    assert list(f.columns) == list(multiday_columns(5))
    assert list(f.index) == [5, 4, 3, 2, 1, 0]
    assert not f.isna().any().any()


def test_one_day_with_history_equals_the_whole_file() -> None:
    df, usd = _frame(ROWS)
    whole = multiday_features(df, usd, days=3)
    day = (df["at"].dt.floor("D") == "2022-09-03").to_numpy()
    before = (df["at"] < "2022-09-03").to_numpy()
    one = multiday_features(
        df[day], usd[day], days=3, history=df[before], history_usd=usd[before]
    )
    pd.testing.assert_frame_equal(one, whole.loc[one.index])


def test_history_must_end_before_target() -> None:
    df, usd = _frame(ROWS)
    with pytest.raises(ValueError, match="history must end"):
        multiday_features(
            df.iloc[2:], usd.iloc[2:], days=3, history=df, history_usd=usd
        )


def test_full_window_days() -> None:
    df, _ = _frame(ROWS)
    assert [d.day for d in full_window_days(df, 3)] == [3, 4]
    assert [d.day for d in full_window_days(df, 1)] == [1, 2, 3, 4]


ACCOUNTS = st.sampled_from(["A", "B", "C", "D", "E"])


@settings(max_examples=60, deadline=None)
@given(
    st.lists(
        st.tuples(
            st.integers(0, 6),
            st.integers(0, 23),
            ACCOUNTS,
            ACCOUNTS,
            st.integers(1, 1000),
        ),
        min_size=1,
        max_size=40,
    ),
    st.integers(1, 5),
)
def test_replay_day_by_day_equals_training(
    rows: list[tuple[int, int, str, str, int]], days: int
) -> None:
    """Any file: scoring each day with all earlier rows as history gives the training numbers."""
    rows = sorted(rows)
    data = [
        (f"2022-09-{1 + d:02d} {h:02d}:00", a, b, float(x)) for d, h, a, b, x in rows
    ]
    df, usd = _frame(data)
    whole = multiday_features(df, usd, days=days)
    day_of = df["at"].dt.floor("D")
    for day in day_of.unique():
        cur = (day_of == day).to_numpy()
        prev = (df["at"] < day).to_numpy()
        one = multiday_features(
            df[cur],
            usd[cur],
            days=days,
            history=df[prev] if prev.any() else None,
            history_usd=usd[prev] if prev.any() else None,
        )
        np.testing.assert_allclose(one.to_numpy(), whole.loc[one.index].to_numpy())
