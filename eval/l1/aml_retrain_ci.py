"""Paired 95% intervals on val for every variant of `ekyc.risk.aml.retrain`.

    uv run --directory backend --with pyarrow python ../eval/l1/aml_retrain_ci.py <retrain --out dir>

Reads the features the retrain cached (`<out>/features/val.parquet`) and the model of each
variant (`<out>/<variant>.json`). Every variant is scored on the same 1,000 resamples of whole
sending accounts (`metrics.bootstrap_rows`, the seed and count of `l1_boot`), so each gap is a
difference inside one resample: against the main variant and against the r02 inputs. Also the
recall of each laundering pattern at the variant's own 0.1% false-alarm point. Never reads the
test part. Writes `<out>/val_ci.json`.
"""

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import xgboost as xgb

from ekyc.eval.metrics import bootstrap_rows, recall_at_false_alarm_rate
from ekyc.risk.aml import retrain as R
from ekyc.risk.aml.data import load_hismall, load_manifest, rows_in
from ekyc.risk.aml.l1_boot import BOOTSTRAP_SEED, RESAMPLES, interval
from ekyc.risk.aml.l1_data import average_precision, load_patterns, pattern_labels
from ekyc.risk.aml.split import SOURCE

BASE = "1d (r02 inputs)"


def model_file(out: Path, name: str) -> Path:
    stem = name.replace(" ", "_").replace(",", "").replace("(", "").replace(")", "")
    return out / f"{stem}.json"


def main(out: Path) -> int:
    t0 = time.perf_counter()
    val = pd.read_parquet(out / "features" / "val.parquet")
    raw = rows_in(load_hismall(SOURCE), load_manifest(), "val").reset_index(drop=True)
    if (
        len(raw) != len(val)
        or not (
            raw["is_laundering"].to_numpy().astype("int8") == val["y"].to_numpy()
        ).all()
    ):
        raise ValueError("cached val features do not line up with the val rows")
    y = val["y"].to_numpy().astype(bool)
    pattern = pattern_labels(
        raw, load_patterns(SOURCE.parent / "HI-Small_Patterns.txt")
    )

    scores: dict[str, np.ndarray] = {}
    for name, (days, graph, no_format) in R.VARIANTS.items():
        booster = xgb.Booster()
        booster.load_model(model_file(out, name))
        scores[name] = booster.predict(
            R._matrix(val, R.columns(list(val.columns), days, graph, no_format))
        )

    def numbers(idx: np.ndarray) -> dict[str, tuple[float, float]]:
        yy = y[idx]
        return {
            n: (
                average_precision(yy, s[idx]),
                recall_at_false_alarm_rate(yy, s[idx], R.FAR).recall,
            )
            for n, s in scores.items()
        }

    full = numbers(np.arange(len(y)))
    draws = [
        numbers(idx)
        for idx in bootstrap_rows(
            y, raw["from_account"].to_numpy(), seed=BOOTSTRAP_SEED, resamples=RESAMPLES
        )
    ]

    def gap(n: str, ref: str, k: int) -> dict:
        return interval(full[n][k] - full[ref][k], [d[n][k] - d[ref][k] for d in draws])

    report = {}
    for n, s in scores.items():
        threshold = recall_at_false_alarm_rate(y, s, R.FAR).threshold
        by_pattern = {
            k: {
                "n": int((pattern == k).sum()),
                "recall": float((s[pattern == k] >= threshold).mean()),
            }
            for k in sorted(set(pattern[y]))
        }
        report[n] = {
            "ap": interval(full[n][0], [d[n][0] for d in draws]),
            "recall_far_0.1pct": interval(full[n][1], [d[n][1] for d in draws]),
            "ap_minus_main": gap(n, R.MAIN, 0),
            "recall_minus_main": gap(n, R.MAIN, 1),
            "ap_minus_r02": gap(n, BASE, 0),
            "recall_minus_r02": gap(n, BASE, 1),
            "recall_by_pattern": by_pattern,
        }
    (out / "val_ci.json").write_text(json.dumps(report, indent=1))
    sys.stdout.write(f"done in {time.perf_counter() - t0:.0f}s\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
