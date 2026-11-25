"""#12 v0 (AML-1): train on train, choose the operating point on val, score, explain with TreeSHAP.

Synthetic data only. Expected values come from worked examples and from the identity that
TreeSHAP contributions plus the bias add up to the model's margin, not from the code's own
arithmetic.
"""

import hashlib
import json
import tempfile
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
import xgboost as xgb

from ekyc.checks.base import CheckFailure
from ekyc.contracts.alert import FeatureContribution
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.risk.aml import train as train_module
from ekyc.risk.aml.data import Part, load_hismall, make_split, rows_in
from ekyc.risk.aml.model import MODEL_INPUTS, AmlModel, inputs, pinned, save
from ekyc.risk.aml.train import operating_point, run, train
from ekyc.risk.replay.config import C1Config, load_model
from ekyc.timing import Timer


def test_a_contribution_is_a_feature_its_value_and_its_shap_and_nothing_else() -> None:
    c = FeatureContribution(feature="from_fan_out", value=7.0, shap=0.25)
    assert (c.feature, c.value, c.shap) == ("from_fan_out", 7.0, 0.25)
    assert (
        FeatureContribution(feature="amount_usd_equiv", value=None, shap=1.2).value
        is None
    )
    try:
        FeatureContribution(feature="x", value=1.0, shap=0.1, account="010/A")  # type: ignore[call-arg]
    except ValueError:
        return
    raise AssertionError("an unknown field must be rejected")


def test_the_operating_point_is_the_lowest_score_that_flags_at_most_the_false_alarm_rate() -> (
    None
):
    # 1000 legitimate scores 0.001 ... 1.000 and four laundering ones. At a 1% false-alarm
    # rate the ten highest legitimate scores (0.991 ... 1.000) may be flagged, not 0.990.
    legit = np.arange(1, 1001) / 1000
    laundering = np.array([0.9995, 0.5, 0.3, 0.0005])
    scores = np.concatenate([legit, laundering])
    y = np.concatenate([np.zeros(1000), np.ones(4)]).astype(int)
    op = operating_point(scores, y, far=0.01)
    assert 0.99 < op.threshold <= 0.991
    assert op.false_alarm_rate == 0.01
    assert (op.recall, op.precision, op.n_flagged) == (0.25, 1 / 11, 11)


def test_tied_legitimate_scores_are_never_split_to_fit_the_false_alarm_rate() -> None:
    # 100 legitimate transactions all at 0.5: flagging one flags all of them (100%), so
    # nothing at 0.5 can be flagged at a 10% rate; a laundering one at 0.9 still is.
    scores = np.array([0.5] * 100 + [0.9])
    y = np.array([0] * 100 + [1])
    op = operating_point(scores, y, far=0.1)
    assert op.threshold > 0.5 and op.false_alarm_rate == 0.0
    assert (op.recall, op.n_flagged) == (1.0, 1)


CFG = CheckThreshold(direction="higher_is_riskier", threshold=None)


def _data(n: int, seed: int) -> tuple[pd.DataFrame, np.ndarray]:
    """Laundering when two of the inputs are high together, plus noise."""
    rng = np.random.default_rng(seed)
    x = pd.DataFrame(
        rng.normal(size=(n, len(MODEL_INPUTS))), columns=list(MODEL_INPUTS)
    )
    y = ((x.iloc[:, 0] + x.iloc[:, 1] + rng.normal(0, 0.5, n)) > 2.0).to_numpy()
    return x, y.astype(int)


def _matrix(x: pd.DataFrame) -> xgb.DMatrix:
    return xgb.DMatrix(x.to_numpy("float32"), feature_names=list(MODEL_INPUTS))


def _fit(
    rounds: int = 30,
) -> tuple[xgb.Booster, pd.DataFrame, pd.DataFrame, np.ndarray]:
    x_train, y_train = _data(3000, 1)
    x_val, y_val = _data(1500, 2)
    result = train(x_train, y_train, x_val, y_val, spw=5.0, rounds=rounds)
    return result.booster, x_train, x_val, y_val


def test_training_learns_the_synthetic_rule_and_early_stops_on_validation() -> None:
    x_train, y_train = _data(3000, 1)
    x_val, y_val = _data(1500, 2)
    result = train(x_train, y_train, x_val, y_val, spw=5.0, rounds=300)
    assert result.val_aucpr > 4 * y_val.mean()  # far above the base rate
    assert result.best_iteration < 299  # stopped early, on the validation aucpr
    assert result.booster.num_boosted_rounds() == result.best_iteration + 1


def _load(root: Path, sha: str, run: str = "aml-1/r01") -> AmlModel:
    return pinned(run, sha, root=root).get(Timer())


def test_the_same_seed_gives_the_same_model_bytes() -> None:
    first, *_ = _fit()
    second, *_ = _fit()
    assert first.save_raw("json") == second.save_raw("json")


def test_a_saved_model_loads_only_as_the_pinned_file_and_scores_like_the_booster(
    tmp_path: Path,
) -> None:
    booster, _, x_val, _ = _fit()
    run = tmp_path / "aml-1" / "r01"
    sha = save(booster, run)
    assert sha == hashlib.sha256((run / "model.json").read_bytes()).hexdigest()
    model = _load(tmp_path, sha)
    assert model.model_version == "aml-1/r01"
    scores = model.score(x_val)
    assert scores.shape == (len(x_val),) and ((scores > 0) & (scores < 1)).all()
    want = booster.predict(_matrix(x_val))
    assert scores == pytest.approx(want, rel=1e-6)


def test_a_loaded_model_fixes_nthread_to_four(tmp_path: Path) -> None:
    booster, *_ = _fit()
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    config = json.loads(model.booster.save_config())
    assert int(config["learner"]["generic_param"]["nthread"]) == 4


def test_the_shap_terms_and_the_bias_add_up_to_the_models_margin(
    tmp_path: Path,
) -> None:
    booster, _, x_val, _ = _fit()
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    contribs = model.contributions(x_val)
    assert contribs.shape == (
        len(x_val),
        len(MODEL_INPUTS) + 1,
    )  # last column: the bias
    margin = booster.predict(_matrix(x_val), output_margin=True)
    assert contribs.sum(axis=1) == pytest.approx(margin, abs=1e-4)


def test_top_contributions_are_the_k_largest_by_size_with_their_values(
    tmp_path: Path,
) -> None:
    booster, _, x_val, _ = _fit()
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    rows = x_val.iloc[:5]
    top = model.top_contributions(rows, k=3)
    contribs = model.contributions(rows)[:, :-1]
    assert len(top) == 5 and all(len(t) == 3 for t in top)
    for i, terms in enumerate(top):
        sizes = [abs(t.shap) for t in terms]
        assert sizes == sorted(sizes, reverse=True)
        assert {t.feature for t in terms} == {
            MODEL_INPUTS[j] for j in np.argsort(-np.abs(contribs[i]), kind="stable")[:3]
        }
        for t in terms:
            if not t.feature.endswith("_usd_equiv"):
                assert t.value == pytest.approx(
                    float(rows.iloc[i][t.feature]), abs=1e-6
                )
            assert t.shap == round(
                t.shap, 6
            )  # fixed rounding: the same text every time
    assert model.top_contributions(rows, k=3) == top  # deterministic


def test_a_missing_model_is_an_error_result_never_a_pass(tmp_path: Path) -> None:
    with pytest.raises(CheckFailure) as err:
        _load(tmp_path, "0" * 64)
    assert err.value.code == "MODEL_MISSING"
    result = load_model(C1Config("aml-1/r01", "0" * 64, 0.5), tmp_path, CFG)
    assert isinstance(result, CheckResult)
    assert (result.check, result.status, result.reasons) == (
        "aml",
        "error",
        ["MODEL_MISSING"],
    )
    assert result.score is None


def test_a_file_that_is_not_the_pinned_one_is_an_error_result(tmp_path: Path) -> None:
    booster, *_ = _fit()
    run = tmp_path / "aml-1" / "r01"
    save(booster, run)
    with pytest.raises(CheckFailure) as err:
        _load(tmp_path, "f" * 64)
    assert err.value.code == "MODEL_HASH_MISMATCH"


def test_a_pinned_file_that_is_not_a_model_is_an_error_result(tmp_path: Path) -> None:
    run = tmp_path / "aml-1" / "r01"
    run.mkdir(parents=True)
    (run / "model.json").write_bytes(b"not a model")
    sha = hashlib.sha256(b"not a model").hexdigest()
    with pytest.raises(CheckFailure) as err:
        _load(tmp_path, sha)
    assert err.value.code == "MODEL_UNREADABLE"


def test_scoring_needs_every_input_and_never_a_nan(tmp_path: Path) -> None:
    booster, _, x_val, _ = _fit()
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    with pytest.raises(ValueError, match="missing inputs"):
        model.score(x_val.drop(columns=[MODEL_INPUTS[0]]))
    nan = x_val.iloc[:2].copy()
    nan.iloc[0, 3] = np.nan
    with pytest.raises(ValueError, match="NaN"):
        model.score(nan)
    shuffled = x_val.iloc[:3][list(reversed(MODEL_INPUTS))]
    assert model.score(shuffled) == pytest.approx(model.score(x_val.iloc[:3]))


def test_scoring_rejects_non_finite_inputs(tmp_path: Path) -> None:
    booster, _, x_val, _ = _fit()
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    for bad in (np.inf, -np.inf):
        frame = x_val.iloc[:2].copy()
        frame.iloc[0, 3] = bad
        with pytest.raises(ValueError, match="non-finite"):
            model.score(frame)


FX = {"US Dollar": Decimal("1"), "Euro": Decimal("0.8534")}
HEADER = (
    "Timestamp,From Bank,Account,To Bank,Account,Amount Received,Receiving Currency,"
    "Amount Paid,Payment Currency,Payment Format,Is Laundering"
)
FORMATS = ["ACH", "Bitcoin", "Cash", "Cheque", "Credit Card", "Reinvestment", "Wire"]


def _frame(flip_test_labels: bool = False) -> pd.DataFrame:
    """Eight synthetic days, 150 transactions a day: 1-4 train, 5-6 val, 7-8 test.
    A large ACH transfer is laundering."""
    rng = np.random.default_rng(3)
    lines = [HEADER]
    for day in range(1, 9):
        for _ in range(150):
            hour, minute = rng.integers(0, 24), rng.integers(0, 60)
            src, dst = rng.choice(12, 2, replace=False)
            amount = float(np.round(rng.lognormal(6, 1.5), 2))
            fmt = FORMATS[int(rng.integers(0, 7))]
            label = int(fmt == "ACH" and amount > 1500)
            if flip_test_labels and day >= 7:
                label = 1 - label
            cur = "Euro" if src % 2 else "US Dollar"
            lines.append(
                f"2022/09/{day:02} {hour:02}:{minute:02},0{src},A{src},0{dst},A{dst},"
                f"{amount},{cur},{amount},{cur},{fmt},{label}"
            )
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "HI-Small_Trans.csv"
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return load_hismall(path)


def _run(df: pd.DataFrame, out_root: Path, spw_power: float = 1.0) -> Path:
    manifest = make_split(
        df,
        train_end=datetime(2022, 9, 5),
        val_end=datetime(2022, 9, 7),
        end=datetime(2022, 9, 9),
    )
    return run(
        df,
        manifest,
        fx=FX,
        out_root=out_root,
        git_sha="a" * 40,
        fx_sha256="b" * 64,
        spw_power=spw_power,
        rounds=40,
    )


def test_a_run_writes_the_model_and_a_manifest_that_pins_it(tmp_path: Path) -> None:
    run_dir = _run(_frame(), tmp_path)
    assert run_dir == tmp_path / "aml-1" / "r01"
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    model_sha = hashlib.sha256((run_dir / "model.json").read_bytes()).hexdigest()
    assert manifest["model_sha256"] == model_sha
    assert manifest["git_sha"] == "a" * 40 and manifest["fx_sha256"] == "b" * 64
    assert manifest["features"] == list(MODEL_INPUTS) and len(MODEL_INPUTS) == 42
    assert manifest["train"]["rows"] == 600 and manifest["val"]["rows"] == 300
    assert manifest["scale_pos_weight"] == pytest.approx(
        (600 - manifest["train"]["laundering"]) / manifest["train"]["laundering"]
    )
    # the operating point: re-score val with the model as served and count by hand
    df = _frame()
    val = df[(df["at"] >= "2022-09-05") & (df["at"] < "2022-09-07")]
    scores = _load(tmp_path, model_sha).score(inputs(val, FX))
    op = manifest["val"]["operating_point"]
    flagged = scores >= op["threshold"]
    legit = val["is_laundering"].to_numpy() == 0
    assert flagged[legit].sum() / legit.sum() == op["false_alarm_rate"] <= 0.001
    assert flagged.sum() == op["n_flagged"]


def test_a_second_run_is_a_new_directory_and_the_first_is_left_alone(
    tmp_path: Path,
) -> None:
    first = _run(_frame(), tmp_path)
    before = (first / "model.json").read_bytes()
    second = _run(_frame(), tmp_path, spw_power=0.5)
    assert second == tmp_path / "aml-1" / "r02"
    assert (first / "model.json").read_bytes() == before
    assert json.loads((second / "manifest.json").read_text())["spw_power"] == 0.5


def test_training_selects_only_train_and_val_and_never_looks_at_test_labels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[str] = []

    def spy(df: pd.DataFrame, manifest: dict[str, Any], part: Part) -> pd.DataFrame:
        asked.append(part)
        return rows_in(df, manifest, part)

    monkeypatch.setattr(train_module, "rows_in", spy)
    one = _run(_frame(), tmp_path / "a")
    assert sorted(set(asked)) == ["train", "val"]
    two = _run(_frame(flip_test_labels=True), tmp_path / "b")
    assert (one / "model.json").read_bytes() == (two / "model.json").read_bytes()


def test_an_amount_in_us_dollars_never_reaches_an_explanation_but_its_shap_does(
    tmp_path: Path,
) -> None:
    # laundering follows two US Dollar amounts, so they sit at the top of the SHAP terms
    usd = [c for c in MODEL_INPUTS if c.endswith("_usd_equiv")]
    assert len(usd) == 13  # amount_usd_equiv, 6 per side: sum, mean, max in and out

    def data(n: int, seed: int) -> tuple[pd.DataFrame, np.ndarray]:
        rng = np.random.default_rng(seed)
        x = pd.DataFrame(
            rng.normal(size=(n, len(MODEL_INPUTS))), columns=list(MODEL_INPUTS)
        )
        y = (x["amount_usd_equiv"] + x["from_out_amount_max_usd_equiv"] > 2.0).astype(
            int
        )
        return x, y.to_numpy()

    x_train, y_train = data(3000, 1)
    x_val, y_val = data(1500, 2)
    booster = train(x_train, y_train, x_val, y_val, spw=5.0, rounds=40).booster
    sha = save(booster, tmp_path / "aml-1" / "r01")
    model = _load(tmp_path, sha)
    top = model.top_contributions(x_val.iloc[:20], k=len(MODEL_INPUTS))
    shown = [t for terms in top for t in terms[:3]]
    assert any(t.feature in usd for t in shown)  # the rule is exercised, not skipped
    for terms in top:
        for t in terms:
            if t.feature in usd:
                assert t.value is None and isinstance(t.shap, float)
            else:
                assert isinstance(t.value, float)
    biggest = [t for terms in top for t in terms if t.feature in usd]
    assert any(
        abs(t.shap) > 0.1 for t in biggest
    )  # still tells the investigator it mattered
    assert '"value":null' in next(
        t for terms in top for t in terms if t.feature in usd
    ).model_dump_json().replace(" ", "")
