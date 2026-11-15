"""The frozen IBM AML HI-Small time split (data.md §5-§7): three parts in time order, a tail cut.

The worked example: 10 rows over 4 days (1-4 Sep 2022), 3 laundering. Boundaries at the start
of 2, 3 and 4 Sep give train = day 1, val = day 2, test = day 3, and day 4 is the dropped tail.
Counts are by hand.
"""

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd
import pytest

from ekyc.contracts.transaction import Transaction
from ekyc.risk.aml import split
from ekyc.risk.aml.data import (
    MANIFEST,
    PARTS,
    load_hismall,
    load_manifest,
    make_split,
    rows_in,
)

ROWS = [  # (timestamp, is_laundering)
    ("2022/09/01 00:20", 0),
    ("2022/09/01 09:00", 1),
    ("2022/09/01 23:59", 0),
    ("2022/09/02 00:00", 0),
    ("2022/09/02 12:00", 0),
    ("2022/09/03 00:00", 1),
    ("2022/09/03 06:00", 0),
    ("2022/09/03 23:30", 0),
    ("2022/09/04 00:00", 1),
    ("2022/09/04 01:00", 1),
]
BOUNDS = {
    "train_end": datetime(2022, 9, 2),
    "val_end": datetime(2022, 9, 3),
    "end": datetime(2022, 9, 4),
}


def _frame() -> pd.DataFrame:
    df = pd.DataFrame(ROWS, columns=["at", "is_laundering"])
    df["at"] = pd.to_datetime(df["at"], format="%Y/%m/%d %H:%M")
    df["txn_id"] = df.index.astype(str)
    return df


def test_parts_are_disjoint_and_in_time_order() -> None:
    df = _frame()
    manifest = make_split(df, **BOUNDS)
    train, val, test = (rows_in(df, manifest, p) for p in ("train", "val", "test"))
    assert set(train.txn_id) & set(val.txn_id) == set()
    assert set(val.txn_id) & set(test.txn_id) == set()
    assert train["at"].max() < val["at"].min() <= val["at"].max() < test["at"].min()


def test_counts_by_hand() -> None:
    manifest = make_split(_frame(), **BOUNDS)
    parts = manifest["parts"]
    assert (parts["train"]["rows"], parts["train"]["laundering"]) == (3, 1)
    assert (parts["val"]["rows"], parts["val"]["laundering"]) == (2, 0)
    assert (parts["test"]["rows"], parts["test"]["laundering"]) == (3, 1)
    assert parts["train"]["start"] == "2022-09-01T00:20:00"
    assert parts["test"]["end"] == "2022-09-04T00:00:00"


def test_the_tail_after_end_is_dropped_and_counted() -> None:
    df = _frame()
    manifest = make_split(df, **BOUNDS)
    assert manifest["dropped_tail"] == {
        "from": "2022-09-04T00:00:00",
        "rows": 2,
        "laundering": 2,
    }
    kept = pd.concat(rows_in(df, manifest, p) for p in ("train", "val", "test"))
    assert len(kept) == 8
    assert "8" not in set(kept.txn_id) and "9" not in set(kept.txn_id)


def test_per_day_counts() -> None:
    manifest = make_split(_frame(), **BOUNDS)
    assert manifest["per_day"] == [
        {"day": "2022-09-01", "rows": 3, "laundering": 1},
        {"day": "2022-09-02", "rows": 2, "laundering": 0},
        {"day": "2022-09-03", "rows": 3, "laundering": 1},
        {"day": "2022-09-04", "rows": 2, "laundering": 2},
    ]


def test_txn_id_is_the_source_row_and_survives_the_split() -> None:
    df = _frame()
    test = rows_in(df, make_split(df, **BOUNDS), "test")
    assert list(test.txn_id) == ["5", "6", "7"]


def test_rows_in_refuses_a_frame_that_is_not_the_frozen_file() -> None:
    df = _frame()
    manifest = make_split(df, **BOUNDS)
    with pytest.raises(ValueError, match="not the same file"):
        rows_in(df.iloc[:-3], manifest, "test")  # a truncated file
    relabelled = df.assign(is_laundering=0)
    with pytest.raises(ValueError, match="not the same file"):
        rows_in(relabelled, manifest, "train")


def test_boundaries_before_the_data_out_of_order_or_aware_are_refused() -> None:
    df = _frame()
    with pytest.raises(ValueError, match="time order"):
        make_split(df, **(BOUNDS | {"train_end": datetime(2022, 8, 1)}))
    with pytest.raises(ValueError, match="time order"):
        make_split(df, **(BOUNDS | {"val_end": datetime(2022, 9, 5)}))
    with pytest.raises(ValueError, match="time order"):
        make_split(df.iloc[:0], **BOUNDS)
    with pytest.raises(ValueError, match="naive"):
        make_split(df, **(BOUNDS | {"end": datetime(2022, 9, 4, tzinfo=UTC)}))


def test_a_part_with_no_rows_is_refused() -> None:
    df = _frame()
    df = df[df["at"].dt.day != 2]  # nothing on the val day
    with pytest.raises(ValueError, match="no rows in val"):
        make_split(df, **BOUNDS)


HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)


def test_the_loaded_frame_is_the_transaction_contract(tmp_path: Path) -> None:
    path = tmp_path / "HI-Small_Trans.csv"
    path.write_text(
        f"{HEADER}\n"
        "2022/09/01 00:20,010,8000EBD30,03208,8000F4580,3697.340,US Dollar,"
        "3697.340,US Dollar,Reinvestment,0\n"
        "2022/09/01 00:21,70,100428660,010,8000EBD30,0.01,Euro,0.02,US Dollar,Cheque,1\n",
        encoding="utf-8",
    )
    df = load_hismall(path)
    assert list(df.from_account) == ["010/8000EBD30", "70/100428660"]
    assert list(df.to_account) == ["03208/8000F4580", "010/8000EBD30"]
    assert list(df.amount_paid) == ["3697.340", "0.02"]  # exact, for Decimal
    assert list(df.txn_id) == ["0", "1"]
    fields = Transaction.model_fields.keys()
    for row in df.to_dict("records"):
        Transaction(**{k: v for k, v in row.items() if k in fields})


def test_the_frozen_manifest_loads_and_adds_up() -> None:
    manifest = load_manifest()
    assert (manifest["name"], manifest["version"]) == ("ibmaml-hismall-split", "v1")
    kept = sum(manifest["parts"][p]["rows"] for p in PARTS)
    assert kept + manifest["dropped_tail"]["rows"] == manifest["source"]["rows"]
    assert sum(d["rows"] for d in manifest["per_day"]) == manifest["source"]["rows"]
    ends = [manifest["parts"][p]["end"] for p in PARTS]
    starts = [manifest["parts"][p]["start"] for p in PARTS]
    assert starts[1:] == ends[:-1] and ends[-1] == manifest["dropped_tail"]["from"]


def test_write_refuses_to_overwrite_the_frozen_manifest() -> None:
    before = MANIFEST.read_bytes()
    assert split.main(["--write", "--train-end", "2022-09-06"]) == 2
    assert MANIFEST.read_bytes() == before
