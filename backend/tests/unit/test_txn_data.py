"""#11 data: reading PaySim light and freezing the split. Synthetic rows only: no PaySim file."""

import json
from pathlib import Path

import pandas as pd
import pytest

from ekyc.risk.txn import data, split
from ekyc.risk.txn.data import (
    default_boundaries,
    load_paysim,
    make_split,
    rows_in,
)

HEADER = (
    "step,type,amount,nameOrig,oldbalanceOrg,newbalanceOrig,nameDest,"
    "oldbalanceDest,newbalanceDest,isFraud,isFlaggedFraud"
)
ROWS = [  # step, type, amount, orig, dest, fraud
    (1, "PAYMENT", "9839.64", "C1", "M1", 0),
    (1, "TRANSFER", "181.00", "C2", "C3", 1),
    (2, "CASH_OUT", "181.00", "C3", "C4", 1),
    (3, "TRANSFER", "500.00", "C2", "C3", 0),
    (4, "CASH_IN", "42.50", "C5", "C6", 0),
    (5, "DEBIT", "10.00", "C1", "C6", 0),
    (6, "PAYMENT", "7.00", "C5", "M1", 0),
    (7, "TRANSFER", "99.00", "C7", "C8", 1),
    (8, "CASH_OUT", "12.00", "C8", "C9", 0),
    (9, "PAYMENT", "3.00", "C9", "M2", 0),
]


def csv(tmp_path: Path) -> Path:
    path = tmp_path / "paysim.csv"
    lines = [
        f"{s},{t},{a},{o},111.0,222.0,{d},333.0,444.0,{f},0"
        for s, t, a, o, d, f in ROWS
    ]
    path.write_text("\n".join([HEADER, *lines]) + "\n", encoding="utf-8")
    return path


def test_the_balances_and_the_simulators_own_flag_are_never_read(
    tmp_path: Path,
) -> None:
    df = load_paysim(csv(tmp_path), chunk_rows=3)

    assert list(df.columns) == [
        "step",
        "type",
        "amount",
        "orig",
        "dest",
        "dest_is_merchant",
        "is_fraud",
    ]
    assert [str(t) for t in df.dtypes] == [
        "int16",
        "int8",
        "float64",
        "int64",
        "int64",
        "bool",
        "int8",
    ]
    assert list(df.index) == list(
        range(10)
    )  # the row number in the file, across chunks


def test_a_name_is_the_same_number_everywhere_and_a_merchant_is_marked(
    tmp_path: Path,
) -> None:
    df = load_paysim(csv(tmp_path), chunk_rows=4)

    c3 = [df.loc[1, "dest"], df.loc[3, "dest"], df.loc[2, "orig"]]
    assert len(set(c3)) == 1  # C3, three times
    assert df["orig"].iloc[0] == df["orig"].iloc[5]  # C1
    assert len({*df["orig"], *df["dest"]}) == 11  # C1..C9, M1, M2
    merchants = [True] + [False] * 5 + [True, False, False, True]
    assert df["dest_is_merchant"].tolist() == merchants
    assert df.loc[0, "type"] == 3 and df.loc[1, "type"] == 4  # PAYMENT, TRANSFER


def test_a_missing_column_or_an_unknown_type_is_refused(tmp_path: Path) -> None:
    path = csv(tmp_path)
    path.write_text(path.read_text().replace("isFraud", "label"), encoding="utf-8")
    with pytest.raises(ValueError, match="isFraud"):
        load_paysim(path)
    path = csv(tmp_path)
    path.write_text(path.read_text().replace("DEBIT", "REFUND"), encoding="utf-8")
    with pytest.raises(ValueError, match="REFUND"):
        load_paysim(path)


def test_the_default_split_is_seventy_fifteen_fifteen_of_the_steps() -> None:
    assert default_boundaries(743) == (
        521,
        632,
    )  # train 1-520, val 521-631, test 632-743
    assert default_boundaries(10) == (8, 9)


def test_the_split_gives_each_step_to_one_part_and_counts_rows_and_fraud(
    tmp_path: Path,
) -> None:
    df = load_paysim(csv(tmp_path))

    parts = make_split(df, train_end=4, val_end=7)["parts"]

    assert parts["train"] == {"start_step": 1, "end_step": 4, "rows": 4, "fraud": 2}
    assert parts["val"] == {"start_step": 4, "end_step": 7, "rows": 3, "fraud": 0}
    assert parts["test"] == {"start_step": 7, "end_step": 10, "rows": 3, "fraud": 1}
    with pytest.raises(ValueError, match="step order"):
        make_split(df, train_end=7, val_end=4)
    with pytest.raises(ValueError, match="step order"):
        make_split(df, train_end=1, val_end=4)


def test_a_part_comes_back_only_for_the_file_the_manifest_was_frozen_from(
    tmp_path: Path,
) -> None:
    df = load_paysim(csv(tmp_path))
    manifest = make_split(df, train_end=4, val_end=7)

    val = rows_in(df, manifest, "val")

    assert val["step"].tolist() == [4, 5, 6]
    manifest["parts"]["val"]["fraud"] = 1
    with pytest.raises(ValueError, match="not the same file"):
        rows_in(df, manifest, "val")


def test_the_manifest_is_written_once_and_the_test_label_count_is_not_printed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    manifest_path = tmp_path / "paysim-split-v1.json"
    monkeypatch.setattr(data, "MANIFEST", manifest_path)
    monkeypatch.setattr(split, "MANIFEST", manifest_path)
    monkeypatch.setattr(split, "SOURCE", csv(tmp_path))

    assert split.main(["--train-end", "4", "--val-end", "7", "--write"]) == 0

    out = capsys.readouterr().out
    assert "train  steps [1, 4): 4 rows, 2 fraud" in out
    assert "test   steps [7, 10): 3 rows\n" in out  # rows, and no label count
    written = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert (
        written["parts"]["test"]["fraud"] == 1
    )  # the count is in the file, not on screen
    assert "isFlaggedFraud" in written["never_read"]
    assert split.main(["--write"]) == 2  # frozen: refuses
    assert "is frozen" in capsys.readouterr().err


def test_an_empty_file_or_a_fraud_flag_outside_zero_and_one_is_refused(
    tmp_path: Path,
) -> None:
    path = tmp_path / "empty.csv"
    path.write_text(HEADER + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no rows"):
        load_paysim(path)
    with pytest.raises(ValueError, match="empty"):
        make_split(pd.DataFrame({"step": [], "is_fraud": []}), train_end=2, val_end=3)
    # 256 would wrap to 0 in an int8 cast and pass a check made after it
    path = csv(tmp_path)
    path.write_text(path.read_text().replace(",1,0\n", ",256,0\n", 1), encoding="utf-8")
    with pytest.raises(ValueError, match="isFraud must be 0 or 1"):
        load_paysim(path)


def test_a_boundary_of_zero_is_not_replaced_by_the_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(split, "MANIFEST", tmp_path / "m.json")
    monkeypatch.setattr(split, "SOURCE", csv(tmp_path))

    with pytest.raises(ValueError, match="step order"):
        split.main(["--train-end", "0"])
