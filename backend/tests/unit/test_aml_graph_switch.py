"""#12 graph features as a switch (D-042): off, a model scores and trains exactly as before; on,
it takes the nine graph columns more.

Synthetic data only; the helpers are those of the v0 model tests.
"""

import json
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ekyc.risk.aml.data import make_split
from ekyc.risk.aml.features import window_features
from ekyc.risk.aml.fx import usd_amounts
from ekyc.risk.aml.graph_features import GRAPH_FEATURES
from ekyc.risk.aml.labels import LABELS
from ekyc.risk.aml.model import GRAPH_MODEL_INPUTS, MODEL_INPUTS, inputs
from ekyc.risk.aml.rules import velocity_rules
from ekyc.risk.aml.train import run
from ekyc.risk.replay.window import score_window, windows
from ekyc.service.monitoring import drift_baseline
from tests.unit.test_aml_model_v0 import FX, _frame, _load


def _train(out_root: Path, *, graph: bool | None) -> Path:
    df = _frame()
    manifest = make_split(
        df,
        train_end=datetime(2022, 9, 5),
        val_end=datetime(2022, 9, 7),
        end=datetime(2022, 9, 9),
    )
    extra = {} if graph is None else {"graph": graph}
    return run(
        df,
        manifest,
        fx=FX,
        out_root=out_root,
        git_sha="a" * 40,
        fx_sha256="b" * 64,
        rounds=40,
        **extra,
    )


def test_with_the_switch_off_the_inputs_are_the_forty_two_columns_of_before() -> None:
    day = _frame().iloc[:300]
    usd = usd_amounts(day, FX)
    before = pd.concat([window_features(day, usd), velocity_rules(day, usd)], axis=1)[
        list(MODEL_INPUTS)
    ]

    pd.testing.assert_frame_equal(inputs(day, FX), before)
    pd.testing.assert_frame_equal(inputs(day, FX, graph=False), before)


def test_with_the_switch_on_the_inputs_are_those_columns_then_the_graph_ones() -> None:
    day = _frame().iloc[:300]

    plain, graph = inputs(day, FX), inputs(day, FX, graph=True)

    assert list(graph.columns) == list(GRAPH_MODEL_INPUTS) and len(graph.columns) == 51
    assert list(graph.columns[:42]) == list(MODEL_INPUTS)
    assert list(graph.columns[42:]) == list(GRAPH_FEATURES)
    pd.testing.assert_frame_equal(graph[list(MODEL_INPUTS)], plain)
    assert not graph.isna().any().any()


def test_a_run_without_the_switch_is_the_run_with_it_off(tmp_path: Path) -> None:
    default = _train(tmp_path / "a", graph=None)
    off = _train(tmp_path / "b", graph=False)

    assert (default / "model.json").read_bytes() == (off / "model.json").read_bytes()


def test_a_model_without_graph_scores_the_same_whatever_columns_come_with_them(
    tmp_path: Path,
) -> None:
    run_dir = _train(tmp_path, graph=False)
    sha = json.loads((run_dir / "manifest.json").read_text())["model_sha256"]
    model = _load(tmp_path, sha)
    val = _frame().iloc[300:600]

    assert not model.uses_graph and model.names == MODEL_INPUTS
    assert np.array_equal(
        model.score(inputs(val, FX)), model.score(inputs(val, FX, graph=True))
    )


def test_a_graph_model_takes_the_graph_columns_and_asks_for_them(
    tmp_path: Path,
) -> None:
    run_dir = _train(tmp_path, graph=True)
    manifest = json.loads((run_dir / "manifest.json").read_text())
    model = _load(tmp_path, manifest["model_sha256"])
    val = _frame().iloc[300:600]

    assert manifest["features"] == list(GRAPH_MODEL_INPUTS)
    assert model.uses_graph and model.names == GRAPH_MODEL_INPUTS
    assert len(model.score(inputs(val, FX, graph=True))) == len(val)
    with pytest.raises(ValueError, match="missing inputs: from_reach_in2"):
        model.score(inputs(val, FX))
    top = model.top_contributions(inputs(val, FX, graph=True), k=51)
    assert {c.feature for row in top for c in row} <= set(LABELS)
    assert all(len(row) == 51 for row in top)


def test_the_replay_and_the_drift_baseline_feed_a_graph_model_its_graph_columns(
    tmp_path: Path,
) -> None:
    run_dir = _train(tmp_path, graph=True)
    model = _load(
        tmp_path, json.loads((run_dir / "manifest.json").read_text())["model_sha256"]
    )
    frame = _frame()
    (_, _, day), *_ = windows(frame[frame["at"] < datetime(2022, 9, 2)])

    assert score_window(model, day, FX, is_flagged=lambda s: s > 0.5) is not None
    assert drift_baseline(frame, model, FX)
