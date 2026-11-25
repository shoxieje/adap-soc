"""AML-1 from scratch: tune inside train, touch val once, report every variant the same way.

    uv run --with pyarrow python -m ekyc.risk.aml.retrain --out ../eval/reports/aml-retrain [--configs 30] [--device cuda]

Protocol (the review of 24 Nov 2026):
1. Features for every train day and for val are built once (`model.inputs` plus
   `multiday.multiday_features`; val gets the train days before it as history) and cached.
2. Train holds 1-6 Sep only. A variant with an N-day window fits on the days whose window lies
   inside train (`full_window_days`); every variant fits on the same days as the main one, so
   the comparison is fair (the 5-day variant has fewer).
3. Tuning never sees val: random configurations are scored on expanding folds inside train
   (fit the first fit days, check the next day), by recall at false-alarm rate 0.1% (the T1
   operating point), then by average precision.
4. The chosen configuration is refit on all fit days with a fixed number of rounds (1.15 x the
   folds' mean best round) and scored on val once per variant. Val picks the variant; test stays
   sealed.
"""

import argparse
import json
import os
import random
import sys
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import xgboost as xgb

from ekyc.eval.metrics import false_alarm_rate_at_recall, recall_at_false_alarm_rate
from ekyc.risk.aml.data import load_hismall, load_manifest, rows_in
from ekyc.risk.aml.fx import load_fx, usd_amounts
from ekyc.risk.aml.l1_data import average_precision
from ekyc.risk.aml.model import inputs
from ekyc.risk.aml.multiday import multiday_features
from ekyc.risk.aml.split import SOURCE

SEED = 20261124
FAR = 0.001
SPACE: dict[str, list[Any]] = {
    "max_depth": [4, 6, 8],
    "min_child_weight": [1, 10, 50, 200],
    "colsample_bytree": [0.5, 0.7, 1.0],
    "subsample": [0.8, 1.0],
    "reg_lambda": [1, 10, 50],
    "max_bin": [256, 512],
    "max_delta_step": [0, 1, 5],
    "spw": [1, 5, 15, 36],
}
FORMAT_COLUMNS = ("payment_format_", "_n_payment_formats")
# name -> (window days or None, one-day graph features, drop the payment-format columns)
VARIANTS: dict[str, tuple[int | None, bool, bool]] = {
    "1d (r02 inputs)": (None, False, False),
    "1d + graph (r03 inputs)": (None, True, False),
    "3d": (3, False, False),
    "3d + graph": (3, True, False),
    "3d + graph, no payment format": (3, True, True),
    "5d + graph": (5, True, False),
}
MAIN = "3d + graph"
MAIN_DAYS = 3  # VARIANTS[MAIN][0]


def _day(x: pd.Series) -> np.ndarray:
    return np.asarray(x.dt.date)


def build(cache: Path) -> tuple[pd.DataFrame, pd.DataFrame]:
    """All columns any variant needs, for train and val, with `day` and `y`; cached."""
    tr_p, va_p = cache / "train.parquet", cache / "val.parquet"
    if tr_p.exists() and va_p.exists():
        return pd.read_parquet(tr_p), pd.read_parquet(va_p)
    df = load_hismall(SOURCE)
    manifest, fx = load_manifest(), load_fx()
    train, val = rows_in(df, manifest, "train"), rows_in(df, manifest, "val")
    del df
    utr, uva = usd_amounts(train, fx), usd_amounts(val, fx)
    out = []
    for part, usd, hist, hist_usd in ((train, utr, None, None), (val, uva, train, utr)):
        x = inputs(part, fx, graph=True)
        for days in (3, 5):
            x = x.join(
                multiday_features(
                    part, usd, days=days, history=hist, history_usd=hist_usd
                )
            )
        x["day"] = _day(part["at"])
        x["y"] = part["is_laundering"].to_numpy().astype("int8")
        out.append(x.reset_index(drop=True))
    cache.mkdir(parents=True, exist_ok=True)
    out[0].to_parquet(tr_p)
    out[1].to_parquet(va_p)
    return out[0], out[1]


def columns(
    all_cols: list[str], days: int | None, graph: bool, no_format: bool
) -> list[str]:
    from ekyc.risk.aml.graph_features import GRAPH_FEATURES
    from ekyc.risk.aml.model import MODEL_INPUTS

    cols = list(MODEL_INPUTS) + (list(GRAPH_FEATURES) if graph else [])
    if days:
        cols += [c for c in all_cols if c.endswith(f"_{days}d")]
    if no_format:
        cols = [c for c in cols if not any(k in c for k in FORMAT_COLUMNS)]
    return cols


def _say(*parts: object) -> None:
    sys.stdout.write(" ".join(str(x) for x in parts) + "\n")
    sys.stdout.flush()


DEVICE = "cpu"  # --device cuda on a Colab GPU: much faster; trees close to, not bit-identical with, the CPU ones


def _params(cfg: dict[str, Any], nthread: int) -> dict[str, Any]:
    p = {k: v for k, v in cfg.items() if k != "spw"}
    return p | {
        "objective": "binary:logistic",
        "eval_metric": "aucpr",
        "tree_method": "hist",
        "learning_rate": 0.05,
        "scale_pos_weight": cfg["spw"],
        "nthread": nthread,
        "device": DEVICE,
        "seed": SEED,
    }


def _metrics(y: np.ndarray, s: np.ndarray) -> dict[str, float]:
    r01 = recall_at_false_alarm_rate(y, s, FAR)
    return {
        "average_precision": average_precision(y, s),
        "recall_at_far_0.1pct": r01.recall,
        "threshold_at_far_0.1pct": r01.threshold,
        "precision_at_far_0.1pct": r01.precision or 0.0,
        "recall_at_far_1pct": recall_at_false_alarm_rate(y, s, 0.01).recall,
        "far_at_recall_80pct": false_alarm_rate_at_recall(y, s, 0.8).false_alarm_rate,
    }


def _matrix(x: pd.DataFrame, cols: list[str]) -> xgb.DMatrix:
    values = x[cols].to_numpy("float32")
    if not np.isfinite(values).all():
        raise ValueError("non-finite input")
    return xgb.DMatrix(values, label=x["y"].to_numpy(), feature_names=cols)


def folds(fit_days: list[date]) -> list[tuple[list[date], date]]:
    """Expanding folds inside the fit days: fit on the first k, check day k + 1 (k >= 1)."""
    return [
        (fit_days[:k], fit_days[k])
        for k in range(max(1, len(fit_days) - 2), len(fit_days))
    ]


def tune(
    train: pd.DataFrame, cols: list[str], fit_days: list[date], n: int, nthread: int
) -> dict[str, Any]:
    rng = random.Random(SEED)
    configs = [{k: rng.choice(v) for k, v in SPACE.items()} for _ in range(n)]
    trials: list[dict[str, Any]] = []
    for i, cfg in enumerate(configs):
        scores, rounds = [], []
        for fit, check in folds(fit_days):
            a, b = train[train["day"].isin(fit)], train[train["day"] == check]
            d_a, d_b = _matrix(a, cols), _matrix(b, cols)
            bst = xgb.train(
                _params(cfg, nthread),
                d_a,
                num_boost_round=2000,
                evals=[(d_b, "check")],
                early_stopping_rounds=80,
                verbose_eval=False,
            )
            best = int(bst.best_iteration)
            s = bst[: best + 1].predict(d_b)
            scores.append(_metrics(b["y"].to_numpy(), s))
            rounds.append(best + 1)
        mean = {k: float(np.mean([m[k] for m in scores])) for k in scores[0]}
        trials.append({"config": cfg, "rounds": rounds, "mean": mean})
        _say(f"trial {i + 1}/{n}", json.dumps(mean))
    trials.sort(
        key=lambda t: (
            t["mean"]["recall_at_far_0.1pct"],
            t["mean"]["average_precision"],
        ),
        reverse=True,
    )
    return {"best": trials[0], "trials": trials}


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--configs", type=int, default=30)
    p.add_argument("--nthread", type=int, default=os.cpu_count() or 4)
    p.add_argument("--variants", nargs="*", default=list(VARIANTS))
    p.add_argument("--device", default="cpu", help="cpu, or cuda on a GPU runtime")
    a = p.parse_args()
    global DEVICE
    DEVICE = a.device
    a.out.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    train, val = build(a.out / "features")
    _say(
        f"features ready in {time.perf_counter() - t0:.0f}s: train {train.shape}, val {val.shape}"
    )

    fit_main = full_window_days_from(train, MAIN_DAYS)
    tuning = tune(
        train,
        columns(list(train.columns), *VARIANTS[MAIN]),
        fit_main,
        a.configs,
        a.nthread,
    )
    (a.out / "tuning.json").write_text(json.dumps(tuning, indent=1, default=str))
    best = tuning["best"]
    n_rounds = int(round(1.15 * float(np.mean(best["rounds"]))))

    report: dict[str, Any] = {
        "config": best["config"],
        "rounds": n_rounds,
        "fit_days_main": [str(d) for d in fit_main],
        "variants": {},
    }
    for name in a.variants:
        days, graph, no_format = VARIANTS[name]
        cols = columns(list(train.columns), days, graph, no_format)
        fit_days = (
            full_window_days_from(train, days)
            if days and days > MAIN_DAYS
            else fit_main
        )
        fit = train[train["day"].isin(fit_days)]
        bst = xgb.train(
            _params(best["config"], a.nthread),
            _matrix(fit, cols),
            num_boost_round=n_rounds,
        )
        s = bst.predict(_matrix(val, cols))
        m = _metrics(val["y"].to_numpy(), s)
        report["variants"][name] = {
            "inputs": len(cols),
            "fit_days": [str(d) for d in fit_days],
            "fit_rows": len(fit),
            "val": m,
        }
        bst.save_model(
            a.out
            / f"{name.replace(' ', '_').replace(',', '').replace('(', '').replace(')', '')}.json"
        )
        _say(name, json.dumps(m))
    (a.out / "report.json").write_text(json.dumps(report, indent=1, default=str))
    _say(f"done in {time.perf_counter() - t0:.0f}s")
    return 0


def full_window_days_from(train: pd.DataFrame, days: int) -> list[date]:
    all_days = sorted(set(train["day"]))
    return all_days[days - 1 :]


if __name__ == "__main__":
    raise SystemExit(main())
