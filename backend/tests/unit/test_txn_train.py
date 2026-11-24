"""TXN-1 (#11): training writes a loadable, repeatable run and never scores the test part.
Synthetic rows only: no PaySim file, no real weights."""

import hashlib
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import xgboost as xgb

from ekyc.eval.metrics import OperatingPoint, at_threshold
from ekyc.risk.txn import train
from ekyc.risk.txn.data import TYPES, make_split, rows_in
from ekyc.risk.txn.features import MODEL_INPUTS, inputs


def world() -> pd.DataFrame:
    """6,000 rows over steps 1-40; the large TRANSFER / CASH_OUT amounts are fraud half the time."""
    rng = np.random.default_rng(5)
    n = 6000
    kind = rng.integers(0, len(TYPES), n)
    amount = rng.lognormal(5.0, 1.5, n)
    risky = np.isin(kind, [TYPES.index("TRANSFER"), TYPES.index("CASH_OUT")]) & (
        amount > 700
    )
    return pd.DataFrame(
        {
            "step": rng.integers(1, 41, n).astype("int16"),
            "type": kind.astype("int8"),
            "amount": amount,
            "orig": rng.integers(0, 3000, n),
            "dest": rng.integers(0, 300, n),
            "dest_is_merchant": rng.random(n) < 0.2,
            "is_fraud": (risky & (rng.random(n) < 0.5)).astype("int8"),
        }
    )


DF = world()
MANIFEST = {
    "name": "paysim-split",
    "version": "test",
    **make_split(DF, train_end=30, val_end=35),
}


def fit(tmp_path: Path, spw_power: float = 0.5) -> Path:
    return train.run(
        DF, MANIFEST, out_root=tmp_path, git_sha="abc", rounds=20, spw_power=spw_power
    )


def test_the_world_has_fraud_to_learn_from_in_train_and_val() -> None:
    assert (
        MANIFEST["parts"]["train"]["fraud"] > 50
        and MANIFEST["parts"]["val"]["fraud"] > 10
    )


def test_a_run_is_a_model_file_and_a_manifest_that_says_how_to_redo_it(
    tmp_path: Path,
) -> None:
    run = fit(tmp_path)

    record = json.loads((run / "manifest.json").read_text(encoding="utf-8"))
    assert (tmp_path / "txn-1" / "r01") == run
    assert record["features"] == list(MODEL_INPUTS) and len(MODEL_INPUTS) == 18
    assert record["seed"] == train.SEED and record["git_sha"] == "abc"
    assert record["params"]["early_stopping_rounds"] == 30
    assert record["split"]["version"] == "test"
    booster = xgb.Booster()
    booster.load_model(bytearray((run / "model.json").read_bytes()))
    assert booster.feature_names == list(MODEL_INPUTS)
    assert (
        record["model_sha256"]
        == hashlib.sha256((run / "model.json").read_bytes()).hexdigest()
    )


def test_the_operating_point_is_chosen_on_val_and_within_the_false_alarm_budget(
    tmp_path: Path,
) -> None:
    record = json.loads((fit(tmp_path) / "manifest.json").read_text(encoding="utf-8"))

    op = record["val"]["operating_point"]
    assert op["false_alarm_rate_target"] == train.FALSE_ALARM_RATE
    assert op["false_alarm_rate"] <= train.FALSE_ALARM_RATE + 1e-12
    assert record["val"]["rows"] == MANIFEST["parts"]["val"]["rows"]
    assert 0.0 < record["val"]["aucpr"] <= 1.0


def test_scale_pos_weight_is_the_square_root_of_the_class_ratio_by_default(
    tmp_path: Path,
) -> None:
    record = json.loads((fit(tmp_path) / "manifest.json").read_text(encoding="utf-8"))
    part = MANIFEST["parts"]["train"]
    ratio = (part["rows"] - part["fraud"]) / part["fraud"]

    assert record["scale_pos_weight"] == pytest.approx(ratio**0.5)
    assert record["spw_power"] == 0.5
    full = json.loads((fit(tmp_path, spw_power=1.0) / "manifest.json").read_text())
    assert full["scale_pos_weight"] == pytest.approx(ratio)


def test_a_rerun_gives_the_same_model_and_a_new_run_never_overwrites_an_old_one(
    tmp_path: Path,
) -> None:
    first, second = fit(tmp_path), fit(tmp_path)

    assert (first.name, second.name) == ("r01", "r02")
    assert (first / "model.json").read_bytes() == (second / "model.json").read_bytes()


def test_the_test_part_is_never_selected_or_scored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def spy(df: pd.DataFrame, manifest: dict, part: str) -> pd.DataFrame:  # type: ignore[type-arg]
        asked.append(part)
        return rows_in(df, manifest, part)  # type: ignore[arg-type]

    monkeypatch.setattr("ekyc.risk.txn.train.rows_in", spy)
    fit(tmp_path)

    assert asked == ["train", "val"]


def test_no_test_row_is_given_to_the_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []

    def spy(df: pd.DataFrame) -> pd.DataFrame:
        seen.append(int(df["step"].max()))
        return inputs(df)

    monkeypatch.setattr("ekyc.risk.txn.train.inputs", spy)
    fit(tmp_path)

    assert seen == [MANIFEST["parts"]["val"]["end_step"] - 1]  # the last val step


def test_a_part_without_fraud_is_refused_with_a_reason(tmp_path: Path) -> None:
    clean = DF.assign(is_fraud=0).astype({"is_fraud": "int8"})
    manifest = {
        "name": "x",
        "version": "t",
        **make_split(clean, train_end=30, val_end=35),
    }

    with pytest.raises(ValueError, match="train part has no fraud"):
        train.run(clean, manifest, out_root=tmp_path, git_sha="abc", rounds=5)


def test_a_threshold_that_flags_nothing_is_written_as_null_not_infinity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def nothing(y: np.ndarray, s: np.ndarray, _rate: float) -> OperatingPoint:
        return at_threshold(y, s, math.inf)

    monkeypatch.setattr("ekyc.risk.txn.train.recall_at_false_alarm_rate", nothing)

    record = json.loads((fit(tmp_path) / "manifest.json").read_text(encoding="utf-8"))

    assert record["val"]["operating_point"]["threshold"] is None
    assert record["val"]["operating_point"]["n_flagged"] == 0
