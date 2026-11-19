"""#12 velocity rules (D-041): binary per transaction, per account per clock hour, in its window.

Every frame is loaded through `load_hismall`, like the real file. Accounts are synthetic
`<bank>/<account>` ids. Each row pays and receives 1.00 Euro unless the test gives an amount;
amounts turn into US Dollars at the test's table, 0.8534 Euro per US Dollar.
"""

import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.contracts.alert import Alert
from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.fx import usd_amounts
from ekyc.risk.aml.rules import rule_hits, velocity_rules

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
Tx = tuple[str, str, str]  # at ("HH:MM" on 1 Sep 2022, or "YYYY/MM/DD HH:MM"), from, to
Money = tuple[str, str]  # amount, currency: what the row pays and receives
FX = {"US Dollar": Decimal("1"), "Euro": Decimal("0.8534")}


def _rules(df: pd.DataFrame) -> pd.DataFrame:
    return velocity_rules(df, usd_amounts(df, FX))


def _load(
    rows: list[Tx], labels: list[int] | None = None, money: list[Money] | None = None
) -> pd.DataFrame:
    lines = [HEADER]
    for i, (at, src, dst) in enumerate(rows):
        (fb, fa), (tb, ta) = src.split("/"), dst.split("/")
        label = labels[i] if labels else 0
        amount, currency = money[i] if money else ("1.00", "Euro")
        when = at if "/" in at else f"2022/09/01 {at}"
        lines.append(
            f"{when},{fb},{fa},{tb},{ta},{amount},{currency},{amount},{currency},"
            f"Wire,{label}"
        )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def test_rapid_fan_out_needs_five_other_receivers_in_one_clock_hour() -> None:
    # A sends to 5 receivers; S to 4, and twice to itself
    rows = [(f"10:{m:02}", "010/A", f"020/R{m}") for m in range(0, 50, 10)]
    rows += [(f"10:{m:02}", "010/S", f"020/R{m}") for m in range(0, 40, 10)]
    rows += [("10:45", "010/S", "010/S"), ("10:50", "010/S", "010/S")]
    f = _rules(_load(rows))
    assert f["RAPID_FAN_OUT"].tolist() == [1] * 5 + [0] * 6


def test_rapid_fan_in_flags_the_receiver_of_three_other_senders_in_one_clock_hour() -> (
    None
):
    # M receives from 3 senders; N from 2, and once from itself
    rows = [(f"10:{m:02}", f"030/S{m}", "040/M") for m in range(0, 30, 10)]
    rows += [(f"10:{m:02}", f"030/S{m}", "040/N") for m in range(0, 20, 10)]
    rows += [("10:45", "040/N", "040/N")]
    f = _rules(_load(rows))
    assert f["RAPID_FAN_IN"].tolist() == [1] * 3 + [0] * 3
    assert f["RAPID_FAN_OUT"].sum() == 0  # each sender sent once


def test_burst_out_counts_ten_transfers_in_one_clock_hour_even_to_one_receiver() -> (
    None
):
    # A sends 10 times to B: a burst, not a fan-out; S sends 9 times, and once to itself
    rows = [(f"10:{m:02}", "010/A", "020/B") for m in range(0, 50, 5)]
    rows += [(f"10:{m:02}", "010/S", "020/B") for m in range(0, 45, 5)]
    rows += [("10:50", "010/S", "010/S")]
    f = _rules(_load(rows))
    assert f["BURST_OUT"].tolist() == [1] * 10 + [0] * 10
    assert f["RAPID_FAN_OUT"].sum() == 0


ACCOUNTS = [f"0{b}/A{i}" for b in (1, 2) for i in range(4)]  # 8 accounts, 2 banks
# equal in US Dollars (1000 = 853.40 Euro), just inside and outside the pass-through ratio,
# and a cent
MONEY: list[Money] = [
    ("1000.00", "US Dollar"),
    ("853.40", "Euro"),
    ("950.00", "US Dollar"),
    ("1200.00", "US Dollar"),
    ("0.01", "Euro"),
]
transfers = st.lists(
    st.tuples(
        st.builds(
            lambda d, h, m: f"2022/09/0{d} {h}:{m:02}",
            st.integers(1, 2),
            st.sampled_from(["10", "11"]),  # two days, two busy hours each
            st.integers(0, 59),
        ),
        st.sampled_from(ACCOUNTS),
        st.sampled_from(ACCOUNTS),
    ),
    min_size=1,
    max_size=40,
)


@settings(max_examples=60, deadline=None)
@given(rows=transfers, labels=st.data())
def test_rules_are_label_blind_order_free_and_the_same_window_by_window(
    rows: list[Tx], labels: st.DataObject
) -> None:
    n = len(rows)
    flags = labels.draw(st.lists(st.integers(0, 1), min_size=n, max_size=n))
    money = labels.draw(st.lists(st.sampled_from(MONEY), min_size=n, max_size=n))
    df = _load(rows, flags, money)
    whole = _rules(df)
    by_window = pd.concat(_rules(w) for _, w in df.groupby(df["at"].dt.floor("D"))).loc[
        list(df["txn_id"])
    ]
    pd.testing.assert_frame_equal(by_window, whole)
    relabelled = df.assign(is_laundering=1 - df["is_laundering"])
    pd.testing.assert_frame_equal(_rules(relabelled), whole)
    shuffled = df.sample(frac=1, random_state=3)
    pd.testing.assert_frame_equal(_rules(shuffled).loc[list(df["txn_id"])], whole)


def test_rule_hits_are_the_alert_evidence_in_rule_order_without_repeats() -> None:
    # A receives from 5 senders (txns 0-4), then fans out to 5 receivers (5-9) in the same
    # hour: two rules on each send, fan-out and pass-through (5 Euro in, 5 Euro out).
    # P pays Q once at noon (10): no rule.
    rows = [(f"10:0{i}", f"030/X{i}", "010/A") for i in range(5)]
    rows += [(f"10:{m:02}", "010/A", f"020/R{m}") for m in range(10, 60, 10)]
    rows += [("12:00", "050/P", "060/Q")]
    f = _rules(_load(rows))
    hits = ["RAPID_FAN_OUT", "PASS_THROUGH"]
    assert rule_hits(f, ["5", "6", "9"]) == hits
    assert rule_hits(f, ["10"]) == []
    alert = Alert(
        alert_id="a1",
        account_id="010/A",
        window_start=datetime(2022, 9, 1),
        window_end=datetime(2022, 9, 2),
        opened_at=datetime(2022, 9, 2),
        transaction_ids=["5", "6", "9"],
        score=None,
        threshold=None,
        velocity_rule_hits=rule_hits(f, ["5", "6", "9"]),
    )
    assert alert.velocity_rule_hits == hits


def test_pass_through_sends_on_90_to_110_percent_of_what_came_in_that_hour() -> None:
    rows = [
        ("10:05", "030/X", "010/A"),
        ("10:30", "010/A", "020/B"),
    ]  # 1000 in, 950 out
    rows += [
        ("10:05", "030/X", "010/G"),
        ("10:30", "010/G", "020/B"),
    ]  # 1000 in, 500 out
    rows += [
        ("10:10", "010/H", "020/B"),
        ("10:40", "030/X", "010/H"),
    ]  # out first, then in
    rows += [("10:30", "010/K", "020/B")]  # 950 out, nothing in
    usd = ["1000.00", "950.00", "1000.00", "500.00", "1000.00", "1000.00", "950.00"]
    f = _rules(_load(rows, money=[(u, "US Dollar") for u in usd]))
    assert f["PASS_THROUGH"].tolist() == [0, 1, 0, 0, 1, 0, 0]


def _edge_hour() -> pd.DataFrame:
    # A sends 1304.39 + 579.35 + 626.79 = 2510.53 and receives 2279.10 + 1.50 + 1.70 =
    # 2282.30 in US Dollars: exactly 1.1 times, the top of the band. In float the ratio
    # lands above 1.1 for every row order.
    sent = ["1304.39", "579.35", "626.79"]
    received = ["2279.10", "1.50", "1.70"]
    rows = [(f"10:{i:02}", "010/A", f"020/X{i}") for i in range(3)]
    rows += [(f"10:{10 + i:02}", f"030/Y{i}", "010/A") for i in range(3)]
    money = [(m, "US Dollar") for m in sent + received]
    return _load(rows, money=money)


def test_pass_through_is_exact_on_the_edge_of_the_band_in_whole_cents() -> None:
    f = _rules(_edge_hour())
    assert f["PASS_THROUGH"].tolist() == [1, 1, 1, 0, 0, 0]


def test_pass_through_does_not_depend_on_the_row_order_on_the_edge() -> None:
    df = _edge_hour()
    whole = _rules(df)
    reversed_ = _rules(df.iloc[::-1])
    pd.testing.assert_frame_equal(reversed_.loc[list(df["txn_id"])], whole)


def test_pass_through_includes_exactly_nine_tenths_and_excludes_one_cent_below() -> (
    None
):
    # A received 1000.00 and sent 900.00 (in 400.00 + 500.00); B sent 899.99
    rows = [("10:00", "010/A", "020/X"), ("10:01", "010/A", "020/Y")]
    rows += [("10:02", "030/R", "010/A")]
    rows += [("11:00", "010/B", "020/X"), ("11:01", "010/B", "020/Y")]
    rows += [("11:02", "030/R", "010/B")]
    amounts = ["400.00", "500.00", "1000.00", "400.00", "499.99", "1000.00"]
    f = _rules(_load(rows, money=[(m, "US Dollar") for m in amounts]))
    assert f["PASS_THROUGH"].tolist() == [1, 1, 0, 0, 0, 0]
