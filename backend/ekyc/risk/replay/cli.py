"""The replay as a command: IBM AML file -> windows -> #12 -> T1 -> alerts -> a JSON summary.

Run it through `eval/replay_aml.py`:

    uv run --directory backend python ../eval/replay_aml.py --max-windows 1 --dry-run

This package may not import the service layer (it imports policy; import-linter S-13 and the
decision-writers contract), so `main` takes what it needs from there as arguments: `replay`
(`ekyc.service.monitoring.replay_aml_windows`), `thresholds` (the C1 thresholds) and `store`. The entry
script wires them, and is the one place that changes when the alert table's store exists.

Exit 0: the replay ran, also when the model is missing (every sender gets a CHECK_ERROR alert,
with a warning on stderr). Exit 2: the data are missing or not the file the frozen split
describes.
"""

import argparse
import json
import os
import sys
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Protocol, TextIO

import pandas as pd

from ekyc.contracts.alert import Alert, AlertExplanation
from ekyc.contracts.check import CheckResult
from ekyc.contracts.thresholds import Thresholds
from ekyc.risk.aml.data import PARTS
from ekyc.risk.aml.fx import load_fx
from ekyc.risk.aml.model import AmlModel
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.replay.config import C1_CONFIG, C1Config, load_c1, load_model
from ekyc.risk.replay.prepare import (
    CACHE_DIR,
    DayFrames,
    clear_cache,
    load_part,
    shift_to,
)
from ekyc.risk.replay.store import AlertSink, InMemoryAlertStore
from ekyc.weights import weights_dir

DATA_ENV = "IBM_AML_DIR"
FILE = SOURCE.name  # HI-Small_Trans.csv
EXIT_NO_DATA = 2


class Replay(Protocol):
    def __call__(
        self,
        df: pd.DataFrame,
        *,
        model: AmlModel | CheckResult,
        thresholds: Thresholds,
        fx: dict[str, Decimal],
        store: AlertSink,
        history: pd.DataFrame | None = None,
    ) -> list[Alert]: ...


class _Recorder:
    """Passes every alert to `inner` and remembers the ones it stored, with their explanation,
    so `--show-top` reads what was opened without looking inside the store."""

    def __init__(self, inner: AlertSink) -> None:
        self.inner = inner
        self.stored: list[tuple[Alert, AlertExplanation | None]] = []

    def open(self, alert: Alert, explanation: AlertExplanation | None) -> bool:
        opened = self.inner.open(alert, explanation)
        if opened:
            self.stored.append((alert, explanation))
        return opened


def _top(
    stored: list[tuple[Alert, AlertExplanation | None]], n: int
) -> list[dict[str, object]]:
    """The `n` highest-scoring alerts, for display: each with the three largest TreeSHAP terms
    of its highest-scoring transaction. Never decides which alerts are opened."""
    scored = [(a, e) for a, e in stored if a.score is not None]
    scored.sort(key=lambda pair: (-(pair[0].score or 0.0), pair[0].alert_id))
    return [
        {
            "alert_id": a.alert_id,
            "account_id": a.account_id,
            "transactions": len(a.transaction_ids),
            "score": a.score,
            "top_features": [
                t.model_dump() for t in (e.items[0].contributions[:3] if e else [])
            ],
        }
        for a, e in scored[:n]
    ]


def _positive(text: str) -> int:
    n = int(text)
    if n < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return n


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="replay_aml", description=__doc__.split("\n")[0])
    p.add_argument(
        "--data",
        type=Path,
        default=Path(os.environ.get(DATA_ENV) or SOURCE.parent),
        help=f"folder holding {FILE} (default: ${DATA_ENV}, else data/raw/ibm-aml)",
    )
    p.add_argument("--weights", type=Path, default=None, help="default: weights_dir()")
    p.add_argument(
        "--config",
        type=Path,
        default=C1_CONFIG,
        help="model registry holding active aml-1 pin and C1 threshold",
    )
    p.add_argument(
        "--part",
        choices=[*PARTS, "all"],
        default="test",
        help="which part of the frozen split to replay (default: test); `all` skips the "
        "split check, for a file that is not the full HI-Small",
    )
    p.add_argument(
        "--cache-dir",
        type=Path,
        default=CACHE_DIR,
        help="where the prepared rows are kept between runs "
        "(default: data/generated/replay-cache, git-ignored)",
    )
    p.add_argument(
        "--no-cache",
        action="store_true",
        help="read the CSV; neither read nor write the cache",
    )
    p.add_argument(
        "--clear-cache",
        action="store_true",
        help="delete the cache first, then run (it is rebuilt)",
    )
    p.add_argument(
        "--as-of",
        type=date.fromisoformat,
        default=None,
        metavar="YYYY-MM-DD",
        help="move the part in time so its last day is this date (a fixed date, never "
        "today); default: the file's own dates. See `prepare.shift_to`",
    )
    p.add_argument(
        "--max-windows",
        type=_positive,
        default=None,
        help="replay only the first N calendar days, so a demo runs fast",
    )
    p.add_argument(
        "--show-top",
        type=_positive,
        default=None,
        metavar="N",
        help="also print the N highest-scoring alerts (display only: the alerts opened and "
        "stored are the same with or without it)",
    )
    p.add_argument(
        "--dry-run",
        action="store_true",
        help="score and print the summary, store nothing",
    )
    return p


def _first_windows(df: pd.DataFrame, n: int) -> pd.DataFrame:
    days = sorted(df["at"].dt.floor("D").unique())
    if len(days) <= n:
        return df
    kept: pd.DataFrame = df[df["at"].dt.floor("D") <= days[n - 1]]
    return kept


def main(
    argv: list[str],
    *,
    replay: Replay,
    thresholds: Callable[[C1Config], Thresholds],
    store: AlertSink,
    out: TextIO | None = None,
    err: TextIO | None = None,
) -> int:
    out, err = out or sys.stdout, err or sys.stderr
    args = _parser().parse_args(argv)

    source = args.data / FILE
    if not source.is_file():
        err.write(
            f"replay_aml: {source} not found. Put the IBM AML HI-Small file there "
            f"(data/download/ibm_aml.py), or pass --data / set {DATA_ENV}.\n"
        )
        return EXIT_NO_DATA
    if args.clear_cache and args.cache_dir.is_dir():
        clear_cache(args.cache_dir)
    try:
        loaded = load_part(
            source, args.part, cache_dir=None if args.no_cache else args.cache_dir
        )
    except (ValueError, KeyError) as e:
        err.write(f"replay_aml: {source} is not the file the split describes: {e}\n")
        return EXIT_NO_DATA
    df = loaded.df
    c1 = load_c1(args.config)
    th = thresholds(c1)
    model = load_model(c1, args.weights or weights_dir(), th.checks["aml"])
    history = None
    if isinstance(model, AmlModel) and model.lookback_days and args.part != "all":
        # a multi-day model reads the days before the part's first (train for val)
        first = df["at"].min().normalize().date()
        history = DayFrames(
            source, cache_dir=None if args.no_cache else args.cache_dir
        ).history(first, model.lookback_days - 1)
    if args.as_of is not None:
        # the whole part, before --max-windows cuts it; the history moves with it
        shift = pd.Timestamp(args.as_of) - df["at"].max().normalize()
        df = shift_to(df, args.as_of)
        if history is not None:
            history = history.assign(at=history["at"] + shift)
    if args.max_windows is not None:
        df = _first_windows(df, args.max_windows)
    if isinstance(model, CheckResult):
        err.write(
            f"replay_aml: WARNING the #12 model {c1.run} is unavailable "
            f"({', '.join(model.reasons)}): every sending account gets a CHECK_ERROR alert "
            "and no score\n"
        )

    recorder = _Recorder(InMemoryAlertStore() if args.dry_run else store)
    alerts = replay(
        df, model=model, thresholds=th, fx=load_fx(), store=recorder, history=history
    )

    summary: dict[str, object] = {
        "part": args.part,
        "as_of": args.as_of.isoformat() if args.as_of else None,
        "cache": loaded.cache,
        "windows": int(df["at"].dt.floor("D").nunique()),
        "alerts": len(alerts),
        "check_error_alerts": sum(a.flag == "CHECK_ERROR" for a in alerts),
        "model_version": (
            model.model_version if isinstance(model, AmlModel) else "unavailable"
        ),
        "threshold": th.checks["aml"].threshold,
        "dry_run": bool(args.dry_run),
    }
    if args.show_top is not None:
        summary["top_alerts"] = _top(recorder.stored, args.show_top)
    out.write(json.dumps(summary, indent=2) + "\n")
    return 0
