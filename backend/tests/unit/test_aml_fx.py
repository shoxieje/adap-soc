"""`fx_v1` (data.md §5): one fixed rate per currency, units per US Dollar, from the train part.

The worked example (amounts as the file writes them):

    paid           in         received       in
    100.00         US Dollar  85.34          Euro        -> 0.8534 Euro per USD
    170.68         Euro       200.00         US Dollar   -> the same rate the other way
    1000.00        US Dollar  105400.00      Yen         -> 105.4 Yen per USD

Euro: (85.34 + 170.68) / (100.00 + 200.00) = 256.02 / 300 = 0.8534. Yen: 105.4.
Euro to Yen through the dollar: 105.4 / 0.8534 = 123.50597 Yen per Euro.

A row is on the rates when what it received is what it paid times the rate, within half a unit
of the last digit each amount is written with (the file rounds both) plus 1e-4 of that amount.
"""

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from ekyc.risk.aml import fx
from ekyc.risk.aml.data import load_hismall, load_manifest, make_split
from ekyc.risk.aml.fx import derive_fx, fx_sha256, load_fx, usd_equiv, write_fx

Row = tuple[str, str, str, str]  # paid, paid in, received, received in
ROWS: list[Row] = [
    ("100.00", "US Dollar", "85.34", "Euro"),
    ("170.68", "Euro", "200.00", "US Dollar"),
    ("1000.00", "US Dollar", "105400.00", "Yen"),
]


def _frame(rows: list[Row]) -> pd.DataFrame:
    df = pd.DataFrame(
        rows,
        columns=[
            "amount_paid",
            "payment_currency",
            "amount_received",
            "receiving_currency",
        ],
    )
    # as `load_hismall` gives them: amounts as text, currencies as categories
    return df.astype({"payment_currency": "category", "receiving_currency": "category"})


def test_units_per_us_dollar_from_both_directions() -> None:
    assert derive_fx(_frame(ROWS)) == {
        "Euro": Decimal("0.8534"),
        "US Dollar": Decimal("1"),
        "Yen": Decimal("105.4"),
    }


def test_rates_are_rounded_to_ten_significant_digits() -> None:
    # 274.51 / 300.00 = 0.915033333...: the table keeps 0.9150333333
    rows = [*ROWS, ("300.00", "US Dollar", "274.51", "Swiss Franc")]
    rate = derive_fx(_frame(rows))["Swiss Franc"]
    assert (rate, str(rate)) == (Decimal("0.9150333333"), "0.9150333333")


def test_a_currency_with_no_us_dollar_pair_is_refused() -> None:
    # Rupee appears, but only against Euro: no dollar side to read its rate from
    rows = [*ROWS, ("10.00", "Euro", "860.61", "Rupee")]
    with pytest.raises(ValueError, match="no US Dollar pair: Rupee"):
        derive_fx(_frame(rows))


def test_rows_within_rounding_pass_and_a_row_off_the_rates_is_refused() -> None:
    on_rates = [
        ("10.00", "Euro", "1235.06", "Yen"),  # 1235.0597..., rounded to the cent
        ("0.01", "Euro", "1.24", "Yen"),  # 1.235, rounded; the paid cent hides 0.62 Yen
    ]
    assert derive_fx(_frame(ROWS + on_rates))["Yen"] == Decimal("105.4")
    off = ("10.00", "Euro", "1300.00", "Yen")  # 65 Yen too many
    with pytest.raises(ValueError, match="1 of 6 cross-currency rows are off"):
        derive_fx(_frame([*ROWS, *on_rates, off]))


def test_a_huge_row_off_by_the_tables_own_precision_is_on_the_rates() -> None:
    # 1e9 Euro to Yen is 123505976095.62 at 105.4 / 0.8534. 10 Yen more is 8e-11 relative:
    # far past the half-unit slack (0.62 Yen), well inside the table's 1e-4 (1.2e7 Yen)
    huge = ("1000000000.00", "Euro", "123505976105.62", "Yen")
    assert derive_fx(_frame([*ROWS, huge]))["Yen"] == Decimal("105.4")


def test_a_row_off_by_more_than_the_tolerance_is_refused_with_its_relative_error() -> (
    None
):
    # 3e-4 above 123505976095.62: three times the 1e-4 tolerance
    off = ("1000000000.00", "Euro", "123543027888.45", "Yen")
    with pytest.raises(ValueError, match=r"1 of 4 .* largest relative error 3\.0e-4"):
        derive_fx(_frame([*ROWS, off]))


def test_a_same_currency_row_that_pays_and_receives_different_amounts_is_refused() -> (
    None
):
    same = [("5.00", "Euro", "5.0", "Euro"), ("7.00", "Yen", "7.00", "Yen")]
    assert derive_fx(_frame(ROWS + same))["Euro"] == Decimal("0.8534")  # 5.00 == 5.0
    with pytest.raises(ValueError, match="pay and receive different amounts: 1"):
        derive_fx(_frame([*ROWS, *same, ("5.00", "Euro", "4.99", "Euro")]))


FX = {"US Dollar": Decimal("1"), "Euro": Decimal("0.8534"), "Yen": Decimal("105.4")}


def test_usd_equiv_divides_by_units_per_dollar() -> None:
    amounts = pd.Series(["85.34", "105400.00", "12.5"])
    currencies = pd.Series(["Euro", "Yen", "US Dollar"], dtype="category")
    out = usd_equiv(amounts, currencies, FX)
    assert out.dtype == "float64"
    assert out.tolist() == pytest.approx([100.0, 1000.0, 12.5], rel=1e-12)


def test_a_currency_missing_from_the_table_is_an_error_never_nan() -> None:
    amounts = pd.Series(["1.00", "2.00"])
    with pytest.raises(ValueError, match="not in the FX table: Rupee"):
        usd_equiv(amounts, pd.Series(["Euro", "Rupee"]), FX)


def test_an_unused_category_the_table_lacks_still_raises() -> None:
    currencies = pd.Series(["Euro", "Euro"], dtype="category").cat.add_categories(
        "Rupee"
    )
    with pytest.raises(ValueError, match="not in the FX table: Rupee"):
        usd_equiv(pd.Series(["1.00", "2.00"]), currencies, FX)


def test_a_missing_currency_value_is_an_error_never_nan() -> None:
    for currencies in (
        pd.Series(["Euro", None], dtype="category"),
        pd.Series(["Euro", None]),
    ):
        with pytest.raises(ValueError, match="not in the FX table: nan"):
            usd_equiv(pd.Series(["1.00", "2.00"]), currencies, FX)


SOURCE = {
    "split": "ibmaml-hismall-split v1",
    "part": "train",
    "source_sha256": "ab" * 32,
}


def test_a_written_table_loads_back_exactly_and_rewrites_to_the_same_bytes(
    tmp_path: Path,
) -> None:
    first, again = tmp_path / "a.json", tmp_path / "b.json"
    write_fx(first, FX, derived_from=SOURCE)
    write_fx(again, dict(reversed(FX.items())), derived_from=SOURCE)
    assert load_fx(first) == FX
    assert first.read_bytes() == again.read_bytes()  # same rows, same file, same hash
    assert fx_sha256(first) == hashlib.sha256(first.read_bytes()).hexdigest()


def test_a_frozen_table_is_never_overwritten(tmp_path: Path) -> None:
    path = tmp_path / "fx-v1.json"
    write_fx(path, FX, derived_from=SOURCE)
    before = path.read_bytes()
    with pytest.raises(FileExistsError, match="frozen"):
        write_fx(path, FX | {"Euro": Decimal("0.9")}, derived_from=SOURCE)
    assert path.read_bytes() == before


HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
CSV = [  # train = 1 Sep, val = 2 Sep, test = 3 Sep; val's Euro rate is not train's
    "2022/09/01 08:00,010,A,020,C,85.34,Euro,100.00,US Dollar,Wire,0",
    "2022/09/01 09:00,010,A,030,D,105400.00,Yen,1000.00,US Dollar,Wire,0",
    "2022/09/02 08:00,010,A,020,C,90.00,Euro,100.00,US Dollar,Wire,1",
    "2022/09/03 08:00,010,A,020,C,5.00,US Dollar,5.00,US Dollar,Wire,0",
]


@pytest.fixture
def frozen_split(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """`fx.main` pointed at a four-row file, its split, and a table path in `tmp_path`."""
    source = tmp_path / "HI-Small_Trans.csv"
    source.write_text("\n".join([HEADER, *CSV]) + "\n", encoding="utf-8")
    split = make_split(
        load_hismall(source),
        train_end=datetime(2022, 9, 2),
        val_end=datetime(2022, 9, 3),
        end=datetime(2022, 9, 4),
    )
    manifest = split | {"source": {"sha256": "cd" * 32}}
    monkeypatch.setattr(fx, "SOURCE", source)
    monkeypatch.setattr(fx, "load_manifest", lambda: manifest)
    monkeypatch.setattr(fx, "FX", tmp_path / "fx-v1.json")
    return tmp_path / "fx-v1.json"


def test_the_table_is_derived_from_the_train_part_only(frozen_split: Path) -> None:
    assert fx.main(["--write"]) == 0
    assert load_fx(frozen_split) == {
        "US Dollar": Decimal("1"),
        "Euro": Decimal("0.8534"),
        "Yen": Decimal("105.4"),
    }
    assert json.loads(frozen_split.read_text(encoding="utf-8"))["derived_from"] == {
        "split": "ibmaml-hismall-split v1",
        "part": "train",
        "source_sha256": "cd" * 32,
    }


def test_write_refuses_a_frozen_table_before_reading_the_file(
    frozen_split: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert fx.main(["--write"]) == 0
    before = frozen_split.read_bytes()

    def read(_: Path) -> None:
        raise AssertionError("read the source with a frozen table")

    monkeypatch.setattr(fx, "load_hismall", read)
    assert fx.main(["--write"]) == 2
    assert frozen_split.read_bytes() == before


def test_the_frozen_table_loads_by_default_and_comes_from_the_frozen_split() -> None:
    table = load_fx()
    assert len(table) == 15
    assert (table["US Dollar"], table["Euro"]) == (Decimal(1), Decimal("0.8534"))
    assert all(rate > 0 for rate in table.values())
    frozen = json.loads(fx.FX.read_text(encoding="utf-8"))["derived_from"]
    assert frozen["part"] == "train"
    assert frozen["source_sha256"] == load_manifest()["source"]["sha256"]
    # the hash data.md §6 records: a checkout that rewrites the file's bytes (CRLF) fails here
    assert fx_sha256() == (
        "5d51d0afad76a0401d292823e9ed194d1d690d95ae659d145da19b7cbbe79323"
    )


def test_usd_equiv_of_no_rows_is_still_float() -> None:
    # an empty window (a frame cut before its first transaction) must keep the feature dtype
    out = usd_equiv(pd.Series([], dtype=str), pd.Series([], dtype=str), FX)
    assert len(out) == 0 and str(out.dtype) == "float64"


def test_to_usd_converts_using_fx_table_and_rejects_unknown_currency() -> None:
    from ekyc.risk.aml.fx import to_usd

    table = load_fx()
    assert to_usd(Decimal("12.345"), "US Dollar", table) == Decimal("12.35")
    assert to_usd(Decimal("12.345"), "USD", table) == Decimal("12.35")
    assert to_usd(Decimal("10540"), "Yen", table) == Decimal("100.00")
    assert to_usd(Decimal("85.34"), "Euro", table) == Decimal("100.00")
    assert to_usd(Decimal("0.008416079636"), "Bitcoin", table) == Decimal("100.00")
    with pytest.raises(ValueError, match="not in the FX table"):
        to_usd(Decimal("10"), "Atlantean", table)
