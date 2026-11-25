"""A multi-day #12 model (AML-1 r04: 3-day account features) is served with the numbers it was
trained on: the replay hands each day the days before it, from the frame itself or from
`history` (the train days before the first replay day), and gets the scores the whole file gives.
"""

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from ekyc.policy.thresholds import load_thresholds
from ekyc.risk.aml.model import AmlModel, input_names, inputs, pinned, save
from ekyc.risk.aml.train import train
from ekyc.risk.replay.config import C1Config
from ekyc.risk.replay.prepare import DayFrames
from ekyc.risk.replay.store import InMemoryAlertStore
from ekyc.risk.replay.window import windows
from ekyc.service.monitoring import c1_thresholds, drift_baseline, replay_aml_windows
from ekyc.timing import Timer
from tests.unit.test_aml_replay_window import FX, _frame, _model, write_csv

DAYS = (1, 2, 3, 4)


def _model3d(root: Path) -> AmlModel:
    """Trained on the real 3-day features of the synthetic file, labelled by one of them, so
    the score moves with what happened on the days before."""
    frame = _frame(DAYS)
    x = inputs(frame, FX, days=3)
    y = np.asarray(x["from_out_degree_3d"] > x["from_out_degree_3d"].median(), np.int64)
    result = train(x, y, x, y, spw=1.0, rounds=20)
    sha = save(result.booster, root / "aml-1" / "r04")
    return pinned("aml-1/r04", sha, root=root).get(Timer())


def _scores(
    df: pd.DataFrame, model: AmlModel, history: pd.DataFrame | None
) -> pd.Series:
    got: list[pd.Series] = []
    th = c1_thresholds(load_thresholds(), C1Config("aml-1/r04", "0" * 64, 0.99))
    replay_aml_windows(
        df,
        model=model,
        thresholds=th,
        fx=FX,
        store=InMemoryAlertStore(),
        on_scored=lambda x, s: got.append(pd.Series(s, index=x.index)),
        history=history,
    )
    out: pd.Series = pd.concat(got)
    return out


def test_a_model_knows_its_window(tmp_path: Path) -> None:
    model = _model3d(tmp_path / "a")
    one_day, _ = _model(tmp_path / "b")
    assert model.names == input_names(days=3)
    assert (model.lookback_days, model.uses_graph) == (3, False)
    assert (one_day.lookback_days, one_day.uses_graph) == (None, False)


def test_replay_day_by_day_scores_like_the_whole_file(tmp_path: Path) -> None:
    model = _model3d(tmp_path)
    frame = _frame(DAYS)
    whole = pd.Series(model.score(inputs(frame, FX, days=3)), index=frame["txn_id"])
    replayed = _scores(frame, model, history=None)
    np.testing.assert_allclose(
        replayed.to_numpy(), whole.loc[replayed.index].to_numpy()
    )


def test_a_day_alone_needs_the_days_before_as_history(tmp_path: Path) -> None:
    model = _model3d(tmp_path)
    frame = _frame(DAYS)
    whole = pd.Series(model.score(inputs(frame, FX, days=3)), index=frame["txn_id"])
    day = frame["at"].dt.day.to_numpy()
    last, before = frame[day == 4], frame[(day == 2) | (day == 3)]

    with_history = _scores(last, model, history=before)
    np.testing.assert_allclose(
        with_history.to_numpy(), whole.loc[with_history.index].to_numpy()
    )
    alone = _scores(last, model, history=None)
    assert not np.allclose(alone.to_numpy(), whole.loc[alone.index].to_numpy())


def test_the_drift_reference_days_get_their_history_too(tmp_path: Path) -> None:
    model = _model3d(tmp_path)
    frame = _frame(DAYS)
    starts = [start for start, _, _ in windows(frame)]
    profiled = drift_baseline(frame, model, FX, first=starts[2])  # days 3 and 4
    own = drift_baseline(frame[frame["at"] >= starts[2]], model, FX)  # no history
    assert profiled["score"] != own["score"]


def test_day_frames_hand_out_the_days_before(tmp_path: Path) -> None:
    path = tmp_path / "HI-Small_Trans.csv"
    write_csv(path, DAYS)
    frames = DayFrames(path, cache_dir=None, split=False)
    before = frames.history(date(2022, 9, 4), 2)
    assert before is not None
    assert sorted(before["at"].dt.day.unique()) == [2, 3]
    assert len(before) == len(frames(date(2022, 9, 2))) + len(frames(date(2022, 9, 3)))
    assert frames.history(date(2022, 9, 1), 2) is None
