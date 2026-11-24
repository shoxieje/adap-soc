"""#11 features and B1, with answers known in advance. Synthetic rows only: no PaySim file."""

import numpy as np
import pandas as pd
import pytest

from ekyc.risk.txn.data import TYPES
from ekyc.risk.txn.features import MODEL_INPUTS, RULES, b1, inputs

TRANSFER = TYPES.index("TRANSFER")
Row = tuple[
    int, int, float, int, int, bool, int
]  # step, type, amount, orig, dest, M?, fraud


def frame(rows: list[Row]) -> pd.DataFrame:
    cols = ["step", "type", "amount", "orig", "dest", "dest_is_merchant", "is_fraud"]
    return pd.DataFrame(rows, columns=cols).astype(
        {
            "step": "int16",
            "type": "int8",
            "amount": "float64",
            "orig": "int64",
            "dest": "int64",
        }
    )


def row(
    step: int,
    orig: int,
    dest: int,
    amount: float = 100.0,
    *,
    merchant: bool = False,
    fraud: int = 0,
) -> Row:
    return (step, TRANSFER, amount, orig, dest, merchant, fraud)


# step 1: account 1 sends to 5 distinct accounts and account 2 also sends to account 10;
# step 2: accounts 3, 4, 5 send to account 20; step 3: account 6 sends 10 times to account 30;
# step 4: account 1 again; step 5: someone sends to account 10 again.
ROWS = [
    *(row(1, 1, d, 100.0 + d) for d in (10, 11, 12, 13, 14)),
    row(1, 2, 10, 50.0),
    *(row(2, o, 20) for o in (3, 4, 5)),
    *(row(3, 6, 30, 10.0) for _ in range(10)),
    row(4, 1, 15),
    row(5, 7, 10),
]
DF = frame(ROWS)
X = inputs(DF)


def test_the_counts_of_a_step_are_exactly_what_the_step_holds() -> None:
    first = X.iloc[0]  # account 1 -> 10 in step 1

    assert first["orig_txns_step"] == 5 and first["orig_dests_step"] == 5
    assert (
        first["dest_txns_step"] == 2 and first["dest_origs_step"] == 2
    )  # 1 and 2 -> 10
    assert first["dest_amount_step_log"] == pytest.approx(np.log1p(110.0 + 50.0))
    assert first["amount_log"] == pytest.approx(np.log1p(110.0))
    assert X.iloc[5]["orig_txns_step"] == 1  # account 2 sent once


def test_a_row_knows_the_earlier_steps_of_its_accounts_and_not_its_own_step() -> None:
    assert X.iloc[0]["orig_prior_txns"] == 0  # step 1, nothing before
    assert X.iloc[19]["orig_prior_txns"] == 5  # account 1 in step 4: five in step 1
    assert X.iloc[20]["dest_prior_txns"] == 2  # account 10 in step 5: two in step 1
    assert X.iloc[20]["orig_prior_txns"] == 0


def test_the_three_rules_fire_at_their_minimums_and_not_one_below() -> None:
    assert X.iloc[0]["RAPID_FAN_OUT"] == 1  # 5 distinct receivers
    assert X.iloc[6]["RAPID_FAN_IN"] == 1  # 3 senders to account 20
    assert X.iloc[9]["BURST_OUT"] == 1  # 10 sends by account 6
    assert X.iloc[9]["RAPID_FAN_OUT"] == 0  # to one account only: not a fan-out
    assert X.iloc[5][list(RULES)].sum() == 0
    nine = inputs(frame([row(3, 6, 30)] * 9))
    assert nine["BURST_OUT"].sum() == 0
    four = inputs(frame([row(1, 1, d) for d in (10, 11, 12, 13)]))
    assert four["RAPID_FAN_OUT"].sum() == 0
    assert b1(DF).tolist() == [1] * 5 + [0] + [1] * 3 + [1] * 10 + [0, 0]


def test_many_senders_to_a_merchant_is_not_a_fan_in() -> None:
    rows = [row(2, o, 20, merchant=True) for o in (3, 4, 5)]

    assert inputs(frame(rows))["RAPID_FAN_IN"].sum() == 0
    assert inputs(frame(rows))["dest_is_merchant"].tolist() == [1.0, 1.0, 1.0]


def test_a_row_does_not_change_when_later_steps_are_added_or_removed() -> None:
    early = DF[DF["step"] <= 3]

    pd.testing.assert_frame_equal(inputs(early), X.loc[early.index])


def test_the_label_and_the_row_order_change_nothing() -> None:
    flipped = DF.assign(is_fraud=1 - DF["is_fraud"])
    shuffled = DF.sample(frac=1.0, random_state=3)

    pd.testing.assert_frame_equal(inputs(flipped), X)
    pd.testing.assert_frame_equal(inputs(shuffled).sort_index(), X)
    assert "is_fraud" not in X.columns and "is_fraud" not in MODEL_INPUTS
    assert not [
        c for c in MODEL_INPUTS if "balance" in c.lower() or "flagged" in c.lower()
    ]
    pd.testing.assert_frame_equal(
        inputs(DF.drop(columns="is_fraud")), X
    )  # not even read


def test_the_type_hour_and_columns_are_what_the_model_is_given() -> None:
    late = frame([row(25, 1, 2), row(26, 1, 2)])
    x = inputs(late)

    assert x["hour_of_day"].tolist() == [0, 1]  # step 25 is hour 0 of day 2
    assert x["type_TRANSFER"].tolist() == [1.0, 1.0] and x["type_CASH_OUT"].sum() == 0
    assert list(x.columns) == list(MODEL_INPUTS)
    assert len(MODEL_INPUTS) == 18
    assert x.isna().sum().sum() == 0


def test_an_empty_frame_gives_an_empty_frame_with_the_columns() -> None:
    empty = DF.iloc[:0]

    x = inputs(empty)

    assert x.empty and list(x.columns) == list(MODEL_INPUTS)
    assert b1(empty).tolist() == []
