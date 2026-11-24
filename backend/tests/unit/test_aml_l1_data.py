"""L1 for #12, its inputs: average precision, one part of the file, B1 on a part.

Synthetic data only, with answers known in advance: no IBM file.
"""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ekyc.risk.aml.data import load_hismall, rows_in
from ekyc.risk.aml.l1_data import (
    UNPATTERNED,
    average_precision,
    b1_on,
    labels01,
    load_part,
    load_patterns,
    pattern_labels,
    slug,
)
from tests.unit.test_aml_replay_window import HEADER


def test_average_precision_on_known_rankings() -> None:
    assert average_precision([1, 0, 1, 0], [0.9, 0.8, 0.7, 0.6]) == pytest.approx(5 / 6)
    assert average_precision([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]) == 1.0
    assert average_precision([0, 0, 1], [0.9, 0.8, 0.1]) == pytest.approx(1 / 3)
    assert average_precision([1, 0], [0.5, 0.5]) == 0.5  # equal scores are one step
    with pytest.raises(ValueError, match="no positive"):
        average_precision([0, 0], [0.1, 0.2])
    with pytest.raises(ValueError, match="same length"):
        average_precision([1, 0], [0.1])


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_a_score_that_is_not_finite_is_refused(bad: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        average_precision([1, 0], [bad, 0.1])


def test_load_part_refuses_the_test_part_and_an_empty_file(tmp_path: Path) -> None:
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text("", encoding="utf-8")
    part = {"start": "2022-09-07T00:00:00", "end": "2022-09-09T00:00:00"}
    manifest = {"parts": {"val": part, "test": part}}
    with pytest.raises(ValueError, match="test part"):
        load_part(path, manifest, "test")
    with pytest.raises(ValueError, match="empty"):
        load_part(path, manifest, "val")


@pytest.mark.parametrize("bad", [[1, 0, -1], [2, 0, 1], [0.5, 0, 1], ["1", "0", "1"]])
def test_labels_that_are_not_zero_or_one_are_refused_not_turned_into_true(
    bad: list[Any],
) -> None:
    with pytest.raises(ValueError, match="0/1"):
        labels01(bad)
    with pytest.raises(ValueError, match="0/1"):
        average_precision(bad, [0.1, 0.2, 0.3])
    assert labels01([1, 0, True, False]).tolist() == [True, False, True, False]
    with pytest.raises(ValueError, match="1-d"):
        labels01([[1, 0]])


def test_load_part_gives_the_rows_of_the_part_exactly_as_the_whole_file_does(
    tmp_path: Path,
) -> None:
    rows = [
        "2022/09/01 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,0",
        "2022/09/07 00:00,0C,C1,0D,D1,20.0,US Dollar,20.0,US Dollar,ACH,1",
        "2022/09/08 23:59,0C,C1,0E,E1,30.0,US Dollar,30.0,US Dollar,Cheque,0",
        "2022/09/07 12:00,0F,F1,0D,D1,40.0,US Dollar,40.0,US Dollar,ACH,0",
        "2022/09/09 00:00,0G,G1,0D,D1,50.0,US Dollar,50.0,US Dollar,ACH,1",
    ]
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    val = {"start": "2022-09-07T00:00:00", "end": "2022-09-09T00:00:00"}
    manifest = {"parts": {"val": {**val, "rows": 3, "laundering": 1}}}

    got = load_part(path, manifest, "val")
    want = rows_in(load_hismall(path), manifest, "val")

    assert list(got["at"]) == list(want["at"])  # file order kept
    assert list(got["is_laundering"]) == list(want["is_laundering"]) == [1, 0, 0]
    assert list(got["from_account"]) == list(want["from_account"])
    assert list(got["txn_id"]) == list(want["txn_id"]) == ["1", "2", "3"]
    assert list(got.index) == list(want.index)  # the row number in the whole file
    assert len(got) == 3  # the 09-01 and 09-09 rows are not held
    with pytest.raises(ValueError, match="not the same file"):
        load_part(path, {"parts": {"val": {**val, "rows": 4, "laundering": 1}}}, "val")


def test_b1_on_a_part_counts_what_the_rules_flag(tmp_path: Path) -> None:
    """Account A sends to 5 different accounts within one hour: RAPID_FAN_OUT hits those 5."""
    rows = [
        f"2022/09/01 10:{m:02},0A,A1,0{m},B{m},10.0,US Dollar,10.0,US Dollar,ACH,1"
        for m in range(5)
    ]
    rows.append("2022/09/01 15:00,0Z,Z1,0Y,Y1,10.0,US Dollar,10.0,US Dollar,ACH,0")
    rows.append("2022/09/01 16:00,0Z,Z1,0X,X1,10.0,US Dollar,10.0,US Dollar,ACH,1")
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")

    out = b1_on(load_hismall(path), {"US Dollar": Decimal("1")})

    assert (out["transactions"], out["laundering"], out["flagged"], out["caught"]) == (
        7,
        6,
        5,
        5,
    )
    assert out["recall"] == pytest.approx(5 / 6)
    assert out["false_alarm_rate"] == 0.0


def test_b1_on_a_part_with_one_class_is_refused(tmp_path: Path) -> None:
    row = "2022/09/01 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,0"
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text(f"{HEADER}\n{row}\n", encoding="utf-8")
    with pytest.raises(ValueError, match="laundering and legitimate"):
        b1_on(load_hismall(path), {"US Dollar": Decimal("1")})


PATTERNS = """BEGIN LAUNDERING ATTEMPT - FAN-OUT:  Max 16-degree Fan-Out
2022/09/07 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,1
2022/09/07 10:05,0A,A1,0C,C1,20.0,US Dollar,20.0,US Dollar,ACH,1
END LAUNDERING ATTEMPT - FAN-OUT

BEGIN LAUNDERING ATTEMPT - CYCLE:  Max 12 hops
2022/09/07 11:00,0D,D1,0E,E1,30.0,US Dollar,30.0,US Dollar,Cheque,1
END LAUNDERING ATTEMPT - CYCLE
"""


def test_the_pattern_file_gives_each_listed_row_its_kind_and_the_rest_unpatterned(
    tmp_path: Path,
) -> None:
    rows = [
        "2022/09/07 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,1",
        "2022/09/07 10:05,0A,A1,0C,C1,20.0,US Dollar,20.0,US Dollar,ACH,1",
        "2022/09/07 11:00,0D,D1,0E,E1,30.0,US Dollar,30.0,US Dollar,Cheque,1",
        "2022/09/07 12:00,0F,F1,0G,G1,40.0,US Dollar,40.0,US Dollar,ACH,1",
        "2022/09/07 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,0",
    ]
    trans = tmp_path / "HI-Small_Trans.csv"
    trans.write_text("\n".join([HEADER, *rows]) + "\n", encoding="utf-8")
    listed = tmp_path / "HI-Small_Patterns.txt"
    listed.write_text(PATTERNS, encoding="utf-8")

    patterns = load_patterns(listed)
    got = pattern_labels(load_hismall(trans), patterns)

    assert sorted(set(patterns.values())) == ["cycle", "fan_out"]
    # the last row is legitimate and equals the first in every field but the label: no kind
    assert got.tolist() == ["fan_out", "fan_out", "cycle", UNPATTERNED, ""]


def test_a_line_listed_twice_keeps_its_first_kind_and_text_outside_an_attempt_is_ignored(
    tmp_path: Path,
) -> None:
    line = "2022/09/07 10:00,0A,A1,0B,B1,10.0,US Dollar,10.0,US Dollar,ACH,1"
    text = "\n".join(
        [
            line,
            "BEGIN LAUNDERING ATTEMPT - STACK",
            line,
            "END LAUNDERING ATTEMPT",
            "BEGIN LAUNDERING ATTEMPT - RANDOM",
            line,
            "short,line",
            "END LAUNDERING ATTEMPT",
        ]
    )
    path = tmp_path / "p.txt"
    path.write_text(text, encoding="utf-8")

    assert list(load_patterns(path).values()) == ["stack"]  # one key, first kind


def test_slug_makes_a_safe_name() -> None:
    assert slug("GATHER-SCATTER") == "gather_scatter"
    assert slug("") == "unnamed"
