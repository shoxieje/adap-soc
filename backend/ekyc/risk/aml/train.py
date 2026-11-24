"""AML-1 (#12 v0): fit XGBoost on the train part, choose the operating point on the val part.

The test part is never selected here: it is read once, in L1, for the run that is served
(D-038). Features come from `model.inputs`, the code serving uses.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
import xgboost as xgb

from ekyc.risk.aml.data import Part, load_hismall, load_manifest, rows_in
from ekyc.risk.aml.fx import fx_sha256, load_fx
from ekyc.risk.aml.model import MODEL_FILE, inputs, pinned, save
from ekyc.risk.aml.split import SOURCE
from ekyc.timing import Timer
from ekyc.weights import weights_dir

FloatArray = npt.NDArray[np.float64]
MODEL_ID = "aml-1"
FALSE_ALARM_RATE = 0.001  # the T1 operating point: validation false-alarm rate 0.1%
SEED = 20260101
NTHREAD = 4  # fixed, so a rerun on another machine builds the same trees
EARLY_STOPPING_ROUNDS = 30
PARAMS = {
    "objective": "binary:logistic",
    "eval_metric": "aucpr",
    "tree_method": "hist",
    "max_depth": 6,
    "learning_rate": 0.05,
}


@dataclass(frozen=True)
class TrainResult:
    booster: xgb.Booster  # trimmed to the best iteration
    best_iteration: int
    val_aucpr: float


def train(
    x_train: pd.DataFrame,
    y_train: npt.NDArray[np.int_],
    x_val: pd.DataFrame,
    y_val: npt.NDArray[np.int_],
    *,
    spw: float,
    rounds: int = 500,
    seed: int = SEED,
) -> TrainResult:
    """Fit on train; stop early on the validation aucpr. Never sees the test part."""
    names = list(x_train.columns)
    dtrain = xgb.DMatrix(
        x_train[names].to_numpy("float32"), label=y_train, feature_names=names
    )
    dval = xgb.DMatrix(
        x_val[names].to_numpy("float32"), label=y_val, feature_names=names
    )
    history: dict[str, dict[str, list[float]]] = {}
    booster = xgb.train(
        PARAMS | {"scale_pos_weight": spw, "nthread": NTHREAD, "seed": seed},
        dtrain,
        num_boost_round=rounds,
        evals=[(dval, "val")],
        early_stopping_rounds=EARLY_STOPPING_ROUNDS,
        evals_result=history,
        verbose_eval=False,
    )
    best = int(booster.best_iteration)
    return TrainResult(booster[: best + 1], best, history["val"]["aucpr"][best])


@dataclass(frozen=True)
class OperatingPoint:
    """Flag a transaction when its score is >= `threshold`, the T1 rule."""

    threshold: float
    false_alarm_rate: float  # flagged legitimate / legitimate
    recall: float
    precision: float
    n_flagged: int


def operating_point(
    scores: FloatArray, y: npt.NDArray[np.int_], *, far: float
) -> OperatingPoint:
    """The lowest threshold whose false-alarm rate on (`scores`, `y`) is at most `far`.

    Ties are never split: a threshold flags every transaction that scores at least as high.
    """
    if not 0 < far < 1:
        raise ValueError("far is a rate between 0 and 1")
    legit = np.sort(scores[y == 0])[::-1]
    if len(legit) == 0 or not (y == 1).any():
        raise ValueError("need legitimate and laundering transactions")
    allowed = int(far * len(legit) + 1e-9)  # legitimate transactions we may flag
    threshold = float(np.nextafter(legit[allowed], np.inf))
    flagged = scores >= threshold
    tp = int((flagged & (y == 1)).sum())
    return OperatingPoint(
        threshold=threshold,
        false_alarm_rate=int((flagged & (y == 0)).sum()) / len(legit),
        recall=tp / int((y == 1).sum()),
        precision=tp / int(flagged.sum()) if flagged.any() else 0.0,
        n_flagged=int(flagged.sum()),
    )


def _labels(part: pd.DataFrame) -> npt.NDArray[np.int_]:
    return part["is_laundering"].to_numpy().astype("int64")


def _next_run(model_dir: Path) -> str:
    taken = [int(p.name[1:]) for p in model_dir.glob("r[0-9]*") if p.name[1:].isdigit()]
    return f"r{max(taken, default=0) + 1:02d}"


def run(
    df: pd.DataFrame,
    manifest: dict[str, Any],
    *,
    fx: dict[str, Decimal],
    out_root: Path,
    git_sha: str,
    fx_sha256: str,
    spw_power: float = 1.0,
    rounds: int = 500,
    seed: int = SEED,
    graph: bool = False,
) -> Path:
    """Fit on the frozen split's train part, choose the operating point on its val part, and
    write `<out_root>/aml-1/<run>/` (`model.json`, `manifest.json`). Returns that directory.

    `scale_pos_weight` is (legitimate / laundering) ** `spw_power` on train: 1.0, or 0.5 to
    compare on validation. With `graph` the model also takes the graph features (D-042); the
    split, parameters, seed, stopping and operating point are the same. The test part is never
    selected.
    """
    parts: dict[Part, pd.DataFrame] = {
        part: rows_in(df, manifest, part) for part in ("train", "val")
    }
    x = {part: inputs(frame, fx, graph=graph) for part, frame in parts.items()}
    y = {part: _labels(frame) for part, frame in parts.items()}
    spw = float((y["train"] == 0).sum() / (y["train"] == 1).sum()) ** spw_power
    result = train(
        x["train"], y["train"], x["val"], y["val"], spw=spw, rounds=rounds, seed=seed
    )
    model_dir = out_root / MODEL_ID
    run_dir = model_dir / _next_run(model_dir)
    model_sha = save(result.booster, run_dir)
    # what serving will load, through the same pin
    model = pinned(f"{MODEL_ID}/{run_dir.name}", model_sha, root=out_root).get(Timer())
    op = operating_point(model.score(x["val"]), y["val"], far=FALSE_ALARM_RATE)
    record = {
        "model_id": MODEL_ID,
        "run": run_dir.name,
        "git_sha": git_sha,
        "split": {
            "name": manifest.get("name"),
            "version": manifest.get("version"),
            "parts": manifest["parts"],
        },
        "fx_sha256": fx_sha256,
        "seed": seed,
        "params": PARAMS
        | {"nthread": NTHREAD, "early_stopping_rounds": EARLY_STOPPING_ROUNDS}
        | {"max_rounds": rounds},
        "spw_power": spw_power,
        "scale_pos_weight": spw,
        "best_iteration": result.best_iteration,
        "features": list(x["train"].columns),
        "libraries": {
            "python": platform.python_version(),
            "xgboost": xgb.__version__,
            "numpy": np.__version__,
            "pandas": pd.__version__,
        },
        "hardware": {
            "machine": platform.machine(),
            "processor": platform.processor(),
            "cpu_count": os.cpu_count(),
        },
        "train": {"rows": len(y["train"]), "laundering": int(y["train"].sum())},
        "val": {
            "rows": len(y["val"]),
            "laundering": int(y["val"].sum()),
            "aucpr": result.val_aucpr,
            "operating_point": {
                "false_alarm_rate_target": FALSE_ALARM_RATE,
                "threshold": op.threshold,
                "false_alarm_rate": op.false_alarm_rate,
                "recall": op.recall,
                "precision": op.precision,
                "n_flagged": op.n_flagged,
            },
        },
        "model_file": MODEL_FILE,
        "model_sha256": model_sha,
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return run_dir


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--spw-power", type=float, default=1.0, help="1.0 = neg/pos, 0.5 = sqrt"
    )
    p.add_argument("--rounds", type=int, default=500)
    p.add_argument(
        "--graph", action="store_true", help="add the graph features (D-042) as inputs"
    )
    args = p.parse_args(argv)
    sha = _git("rev-parse", "HEAD") + (
        "-dirty" if _git("status", "--porcelain") else ""
    )
    run_dir = run(
        load_hismall(SOURCE),
        load_manifest(),
        fx=load_fx(),
        out_root=weights_dir(),
        git_sha=sha,
        fx_sha256=fx_sha256(),
        spw_power=args.spw_power,
        rounds=args.rounds,
        graph=args.graph,
    )
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    val = json.dumps(manifest["val"], indent=2)
    # the run id, not the path: a console may not encode the path
    sys.stdout.write(f"{MODEL_ID}/{run_dir.name}\n{val}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
