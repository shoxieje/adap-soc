"""TXN-1 (#11): fit XGBoost on the train steps of paysim-split v1, choose the operating point on val.

The test part is never selected here and never scored: it is read once, in L1, for the run that is
pinned (D-038). The inputs come from `features.inputs`, the same code for every part. The run is
written to `data/weights/txn-1/<run>/` (`model.json`, `manifest.json`), never over an old run.
This run is not pinned in `ekyc/models.yaml`: pinning is the Lead's.
"""

import argparse
import json
import math
import os
import platform
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt
import pandas as pd
import xgboost as xgb

from ekyc.eval.metrics import recall_at_false_alarm_rate
from ekyc.risk.aml.model import MODEL_FILE, save
from ekyc.risk.txn.data import SOURCE, Part, load_manifest, load_paysim, rows_in
from ekyc.risk.txn.features import MODEL_INPUTS, inputs
from ekyc.weights import weights_dir

MODEL_ID = "txn-1"
FALSE_ALARM_RATE = (
    0.001  # provisional operating point: val false-alarm rate 0.1% (as #12's T1)
)
SEED = 20261124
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


def matrix(x: pd.DataFrame, y: npt.NDArray[np.int_] | None = None) -> xgb.DMatrix:
    names = list(MODEL_INPUTS)
    return xgb.DMatrix(x[names].to_numpy("float32"), label=y, feature_names=names)


def score(booster: xgb.Booster, x: pd.DataFrame) -> npt.NDArray[np.float64]:
    return np.asarray(booster.predict(matrix(x)), dtype=np.float64)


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
    history: dict[str, dict[str, list[float]]] = {}
    booster = xgb.train(
        PARAMS | {"scale_pos_weight": spw, "nthread": NTHREAD, "seed": seed},
        matrix(x_train, y_train),
        num_boost_round=rounds,
        evals=[(matrix(x_val, y_val), "val")],
        early_stopping_rounds=EARLY_STOPPING_ROUNDS,
        evals_result=history,
        verbose_eval=False,
    )
    best = int(booster.best_iteration)
    return TrainResult(booster[: best + 1], best, history["val"]["aucpr"][best])


def _next_run(model_dir: Path) -> str:
    taken = [int(p.name[1:]) for p in model_dir.glob("r[0-9]*") if p.name[1:].isdigit()]
    return f"r{max(taken, default=0) + 1:02d}"


def run(
    df: pd.DataFrame,
    manifest: dict[str, Any],
    *,
    out_root: Path,
    git_sha: str,
    spw_power: float = 0.5,
    rounds: int = 500,
    seed: int = SEED,
) -> Path:
    """Fit on the frozen split's train part, choose the operating point on its val part, and
    write `<out_root>/txn-1/<run>/`. Returns that directory. `scale_pos_weight` is
    (legitimate / fraud) ** `spw_power` on train."""
    parts: dict[Part, pd.DataFrame] = {
        part: rows_in(df, manifest, part) for part in ("train", "val")
    }
    for part, frame in parts.items():
        if not frame["is_fraud"].any():
            raise ValueError(
                f"the {part} part has no fraud: nothing to fit or to tune on"
            )
    # train and val are the first steps of the file, so a row sees all its earlier steps; the
    # test rows are never given to `inputs`
    x_all = inputs(pd.concat([parts["train"], parts["val"]]))
    x = {part: x_all.loc[frame.index] for part, frame in parts.items()}
    y = {
        part: frame["is_fraud"].to_numpy().astype("int64")
        for part, frame in parts.items()
    }
    del x_all
    spw = float((y["train"] == 0).sum() / (y["train"] == 1).sum()) ** spw_power
    result = train(
        x["train"], y["train"], x["val"], y["val"], spw=spw, rounds=rounds, seed=seed
    )
    model_dir = out_root / MODEL_ID
    run_dir = model_dir / _next_run(model_dir)
    model_sha = save(result.booster, run_dir)
    s_val = score(result.booster, x["val"])
    op = recall_at_false_alarm_rate(y["val"].astype(bool), s_val, FALSE_ALARM_RATE)
    record = {
        "model_id": MODEL_ID,
        "run": run_dir.name,
        "git_sha": git_sha,
        "split": {
            "name": manifest.get("name"),
            "version": manifest.get("version"),
            "parts": manifest["parts"],
        },
        "seed": seed,
        "params": PARAMS
        | {"nthread": NTHREAD, "early_stopping_rounds": EARLY_STOPPING_ROUNDS}
        | {"max_rounds": rounds},
        "spw_power": spw_power,
        "scale_pos_weight": spw,
        "best_iteration": result.best_iteration,
        "features": list(MODEL_INPUTS),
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
        "train": {"rows": len(y["train"]), "fraud": int(y["train"].sum())},
        "val": {
            "rows": len(y["val"]),
            "fraud": int(y["val"].sum()),
            "aucpr": result.val_aucpr,
            "operating_point": {
                "false_alarm_rate_target": FALSE_ALARM_RATE,
                "threshold": op.threshold
                if math.isfinite(op.threshold)
                else None,  # nothing flagged
                "false_alarm_rate": op.false_alarm_rate,
                "recall": op.recall,
                "precision": op.precision,
                "n_flagged": op.flagged,
            },
        },
        "model_file": MODEL_FILE,
        "model_sha256": model_sha,
    }
    (run_dir / "manifest.json").write_text(
        json.dumps(record, indent=2, sort_keys=True, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return run_dir


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args], capture_output=True, text=True, check=True
    ).stdout.strip()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--spw-power", type=float, default=0.5, help="1.0 = neg/pos, 0.5 = sqrt"
    )
    p.add_argument("--rounds", type=int, default=500)
    args = p.parse_args(argv)
    sha = _git("rev-parse", "HEAD") + (
        "-dirty" if _git("status", "--porcelain") else ""
    )
    run_dir = run(
        load_paysim(SOURCE),
        load_manifest(),
        out_root=weights_dir(),
        git_sha=sha,
        spw_power=args.spw_power,
        rounds=args.rounds,
    )
    manifest = json.loads((run_dir / "manifest.json").read_text(encoding="utf-8"))
    sys.stdout.write(
        f"{MODEL_ID}/{run_dir.name}\n{json.dumps(manifest['val'], indent=2)}\n"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
