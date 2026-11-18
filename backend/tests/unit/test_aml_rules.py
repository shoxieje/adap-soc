"""#12 velocity rules (D-041): binary per transaction, per account per clock hour, in its window.

Every frame is loaded through `load_hismall`, like the real file. Accounts are synthetic
`<bank>/<account>` ids; amounts and currencies do not matter to these rules.
"""

import tempfile
from datetime import datetime
from pathlib import Path

import pandas as pd
from hypothesis import given, settings
from hypothesis import strategies as st

from ekyc.contracts.alert import Alert
from ekyc.risk.aml.data import load_hismall
from ekyc.risk.aml.rules import rule_hits, velocity_rules

HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
Tx = tuple[str, str, str]  # at ("HH:MM" on 1 Sep 2022, or "YYYY/MM/DD HH:MM"), from, to


def _load(rows: list[Tx], labels: list[int] | None = None) -> pd.DataFrame:
    lines = [HEADER]
    for i, (at, src, dst) in enumerate(rows):
        (fb, fa), (tb, ta) = src.split("/"), dst.split("/")
        label = labels[i] if labels else 0
        when = at if "/" in at else f"2022/09/01 {at}"
        lines.append(f"{when},{fb},{fa},{tb},{ta},1.00,Euro,1.00,Euro,Wire,{label}")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def test_rapid_fan_out_needs_five_other_receivers_in_one_clock_hour() -> None:
    # A sends to 5 receivers; S to 4, and twice to itself
    rows = [(f"10:{m:02}", "010/A", f"020/R{m}") for m in range(0, 50, 10)]
    rows += [(f"10:{m:02}", "010/S", f"020/R{m}") for m in range(0, 40, 10)]
    rows += [("10:45", "010/S", "010/S"), ("10:50", "010/S", "010/S")]
    f = velocity_rules(_load(rows))
    assert f["RAPID_FAN_OUT"].tolist() == [1] * 5 + [0] * 6


def test_rapid_fan_in_flags_the_receiver_of_three_other_senders_in_one_clock_hour() -> (
    None
):
    # M receives from 3 senders; N from 2, and once from itself
    rows = [(f"10:{m:02}", f"030/S{m}", "040/M") for m in range(0, 30, 10)]
    rows += [(f"10:{m:02}", f"030/S{m}", "040/N") for m in range(0, 20, 10)]
    rows += [("10:45", "040/N", "040/N")]
    f = velocity_rules(_load(rows))
    assert f["RAPID_FAN_IN"].tolist() == [1] * 3 + [0] * 3
    assert f["RAPID_FAN_OUT"].sum() == 0  # each sender sent once


def test_burst_out_counts_ten_transfers_in_one_clock_hour_even_to_one_receiver() -> (
    None
):
    # A sends 10 times to B: a burst, not a fan-out; S sends 9 times, and once to itself
    rows = [(f"10:{m:02}", "010/A", "020/B") for m in range(0, 50, 5)]
    rows += [(f"10:{m:02}", "010/S", "020/B") for m in range(0, 45, 5)]
    rows += [("10:50", "010/S", "010/S")]
    f = velocity_rules(_load(rows))
    assert f["BURST_OUT"].tolist() == [1] * 10 + [0] * 10
    assert f["RAPID_FAN_OUT"].sum() == 0


def test_pass_through_is_receiving_five_and_sending_on_in_the_same_clock_hour() -> None:
    def receive(account: str, minute: int, times: int) -> list[Tx]:
        return [(f"10:{minute + i:02}", f"030/X{i}", account) for i in range(times)]

    rows = receive("010/A", 0, 5) + [("10:30", "010/A", "020/B")]  # 5 in, then out
    rows += receive("010/G", 0, 4) + [("10:30", "010/G", "020/B")]  # only 4 in
    rows += receive("010/C", 55, 5) + [("11:00", "010/C", "020/D")]  # out next hour
    rows += [("10:10", "010/E", "010/E")] * 5 + [("10:20", "010/E", "020/F")]  # self
    f = velocity_rules(_load(rows)).set_axis(range(len(rows)))
    sends = [5, 10, 16, 22]  # the A, G, C and E transfers to B, B, D and F
    assert f.loc[sends, "PASS_THROUGH"].tolist() == [1, 0, 0, 0]
    assert f["PASS_THROUGH"].sum() == 1


ACCOUNTS = [f"0{b}/A{i}" for b in (1, 2) for i in range(4)]  # 8 accounts, 2 banks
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
    flags = labels.draw(
        st.lists(st.integers(0, 1), min_size=len(rows), max_size=len(rows))
    )
    df = _load(rows, flags)
    whole = velocity_rules(df)
    by_window = pd.concat(
        velocity_rules(w) for _, w in df.groupby(df["at"].dt.floor("D"))
    ).loc[list(df["txn_id"])]
    pd.testing.assert_frame_equal(by_window, whole)
    relabelled = df.assign(is_laundering=1 - df["is_laundering"])
    pd.testing.assert_frame_equal(velocity_rules(relabelled), whole)
    shuffled = df.sample(frac=1, random_state=3)
    pd.testing.assert_frame_equal(
        velocity_rules(shuffled).loc[list(df["txn_id"])], whole
    )


def test_rule_hits_are_the_alert_evidence_in_rule_order_without_repeats() -> None:
    # A receives from 5 senders (txns 0-4), then fans out to 5 receivers (5-9) in the same
    # hour: two rules on each send. P pays Q once at noon (10): no rule.
    rows = [(f"10:0{i}", f"030/X{i}", "010/A") for i in range(5)]
    rows += [(f"10:{m:02}", "010/A", f"020/R{m}") for m in range(10, 60, 10)]
    rows += [("12:00", "050/P", "060/Q")]
    f = velocity_rules(_load(rows))
    assert rule_hits(f, ["5", "6", "9"]) == ["RAPID_FAN_OUT", "PASS_THROUGH"]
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
    assert alert.velocity_rule_hits == ["RAPID_FAN_OUT", "PASS_THROUGH"]
