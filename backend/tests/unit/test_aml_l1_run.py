"""L1 for #12: the harness never reads the test part. No IBM file, no served model."""

import json
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace
from typing import Any, cast

import numpy as np
import pandas as pd
import pytest

from ekyc.risk.aml import l1_run
from ekyc.risk.aml.rules import RULES


def test_the_test_part_is_refused_and_the_harness_names_read_sealed(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code = l1_run.main(["--part", "test", "--data", str(tmp_path)])

    err = capsys.readouterr().err
    assert code == l1_run.EXIT_REFUSED
    assert "read_sealed" in err
    assert "not found" not in err  # refused before the data was even looked for


def test_there_is_no_flag_that_lets_the_test_part_through(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        l1_run.main(["--part", "test", "--final", "--data", str(tmp_path)])


def test_train_is_not_a_part_the_harness_offers(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        l1_run.main(["--part", "train", "--data", str(tmp_path)])


def test_a_missing_file_is_named_and_refused(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    (tmp_path / "HI-Small_Trans.csv").write_text("x", encoding="utf-8")

    code = l1_run.main(["--data", str(tmp_path)])

    assert code == l1_run.EXIT_REFUSED
    assert "HI-Small_Patterns.txt not found" in capsys.readouterr().err


def test_resamples_below_one_is_refused_not_a_traceback(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code = l1_run.main(["--resamples", "0", "--data", str(tmp_path)])

    assert code == l1_run.EXIT_REFUSED
    assert "--resamples" in capsys.readouterr().err


class _Model:
    model_version = "aml-1/r99"
    uses_graph = False
    lookback_days = None  # one-day inputs: no train days are loaded as history

    def score(self, x: pd.DataFrame) -> np.ndarray:
        return x["fake_score"].to_numpy()


def _part() -> pd.DataFrame:
    """60 accounts of 10 rows over two days; the first 10 accounts launder on every row."""
    n = 600
    y = np.r_[np.ones(100, int), np.zeros(n - 100, int)]
    return pd.DataFrame(
        {
            "at": pd.Timestamp("2022-09-07") + pd.to_timedelta(np.arange(n) % 2, "D"),
            "is_laundering": y,
            "from_account": [f"b/{i // 10}" for i in range(n)],
        }
    )


def test_the_val_run_writes_a_summary_and_a_report_from_the_pinned_model(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in ("HI-Small_Trans.csv", "HI-Small_Patterns.txt"):
        (tmp_path / name).write_text("x", encoding="utf-8")
    part = _part()
    reads: list[str] = []

    def load_part(_src: Path, _m: dict[str, Any], which: str) -> pd.DataFrame:
        reads.append(which)
        return part

    def inputs(
        frame: pd.DataFrame,
        _fx: object,
        *,
        graph: bool,
        days: int | None,
        history: pd.DataFrame | None,
    ) -> pd.DataFrame:
        assert graph == _Model.uses_graph
        assert (days, history) == (None, None)
        x = pd.DataFrame(dict.fromkeys(RULES, 0.0), index=frame.index)
        x[RULES[0]] = np.r_[np.ones(50), np.zeros(len(frame) - 50)]
        x["fake_score"] = np.r_[np.full(80, 0.9), np.full(20, 0.1), np.zeros(500)]
        return x

    train_b1 = {
        "transactions": 3248921,
        "laundering": 2530,
        "flagged": 332676,
        "flagged_share": 0.1024,
        "caught": 733,
        "recall": 733 / 2530,
        "false_alarm_rate": 0.1022,
    }
    c1 = SimpleNamespace(threshold=0.5, run="r99", model_sha256="d" * 64)
    monkeypatch.setattr(l1_run, "load_part", load_part)
    monkeypatch.setattr(l1_run, "inputs", inputs)
    monkeypatch.setattr(l1_run, "b1_on", lambda _p, _fx: train_b1)
    monkeypatch.setattr(l1_run, "load_c1", lambda _cfg: c1)
    monkeypatch.setattr(l1_run, "load_model", lambda *_a: _Model())
    monkeypatch.setattr(l1_run, "AmlModel", _Model)
    monkeypatch.setattr(l1_run, "load_patterns", lambda _p: {})
    monkeypatch.setattr(
        l1_run,
        "pattern_labels",
        lambda frame, _p: np.where(frame["is_laundering"] == 1, "unpatterned", ""),
    )
    out = tmp_path / "out"

    code = l1_run.main(
        ["--data", str(tmp_path), "--out", str(out), "--resamples", "40"]
    )

    assert code == 0, capsys.readouterr().err
    assert reads == ["train", "val"]  # never the test part
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["sources"]["part"] == "val"
    assert summary["sources"]["model"] == "aml-1/r99"
    assert summary["sources"]["c1_threshold"] == 0.5
    assert summary["sources"]["c1_config"] == "backend/ekyc/models.yaml"
    assert summary["b1_train_check"]["matches"] is True
    assert summary["numbers"]["c1_recall"]["value"] == pytest.approx(0.8)
    assert summary["numbers"]["c1_alerts_per_10k"]["resamples"] == 40
    assert summary["patterns"] == {"unpatterned": 100}
    report = (out / "report.md").read_text(encoding="utf-8")
    assert "aml-1/r99" in report and "Khớp nhật ký | có" in report


def test_a_repo_path_is_shown_with_forward_slashes_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """summary.json records the same config path on every machine."""

    class WindowsPath(PureWindowsPath):
        def resolve(self) -> WindowsPath:
            return self

    monkeypatch.setattr(
        l1_run, "MANIFEST", WindowsPath(r"C:\repo\data\manifests\ibm-aml.json")
    )
    shown = l1_run._shown(cast(Path, WindowsPath(r"C:\repo\backend\ekyc\models.yaml")))
    assert shown == "backend/ekyc/models.yaml"
