"""Run L1 for #12 on the validation part (`eval/l1/aml.py`): the model against B1, with intervals.

    uv run --directory backend python ../eval/l1/aml.py [--skip-train-b1] [--resamples N]

What is measured, and how, is in `l1` (the model and B1), `l1_extras` (alerts, patterns),
`l1_boot` (the intervals) and `l1_data` (the rows). This file reads the part, scores it as the
replay does (`model.inputs`, D-040), and writes `eval/reports/<run_id>/summary.json` and
`report.md` (git-ignored, like every generated report).

**It never reads the test part.** `--part test` is refused: the test result opens once, at the
final run, through `ekyc.registry.read_sealed` (eval-plan §1.1, D-038). There is no flag that
lets it through. Nothing here chooses a threshold or a model: the model and the C1 threshold
are the pinned run of `ekyc/models.yaml`.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import cast

import numpy as np
import pandas as pd

from ekyc.contracts.thresholds import CheckThreshold
from ekyc.io import file_sha256
from ekyc.risk.aml.data import MANIFEST, load_manifest
from ekyc.risk.aml.fx import fx_sha256, load_fx
from ekyc.risk.aml.l1 import evaluate
from ekyc.risk.aml.l1_boot import BOOTSTRAP_SEED, LEVEL, RESAMPLES
from ekyc.risk.aml.l1_data import b1_on, load_part, load_patterns, pattern_labels
from ekyc.risk.aml.l1_extras import evaluate_extras
from ekyc.risk.aml.l1_report import B1Reference, B1TrainCheck, Summary, markdown
from ekyc.risk.aml.model import AmlModel, inputs
from ekyc.risk.aml.rules import RULES
from ekyc.risk.aml.split import SOURCE
from ekyc.risk.replay.config import C1_CONFIG, load_c1, load_model
from ekyc.weights import weights_dir

PATTERNS_FILE = "HI-Small_Patterns.txt"
# AML-B1/r03 (experiment log): B1 on the train part (2,530 laundering), the figure D-041 gives
B1_TRAIN_REFERENCE: B1Reference = {
    "flagged": 332676,
    "caught": 733,
    "recall": 733 / 2530,
}
EXIT_REFUSED = 2


def _git() -> str:
    def run(*a: str) -> str:
        return subprocess.run(
            ["git", *a], capture_output=True, text=True, check=True
        ).stdout.strip()

    try:
        return run("rev-parse", "--short=12", "HEAD") + (
            "-dirty" if run("status", "--porcelain") else ""
        )
    except OSError, subprocess.CalledProcessError:
        return "unknown"


def _shown(path: Path) -> str:
    """A repo file as its repo path; a file elsewhere as given."""
    try:
        return path.resolve().relative_to(MANIFEST.parents[2]).as_posix()
    except ValueError:
        return str(path)


def _refuse(message: str) -> int:
    sys.stderr.write(f"l1_aml: {message}\n")
    return EXIT_REFUSED


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(prog="l1_aml", description=__doc__.split("\n")[0])
    p.add_argument(
        "--data",
        type=Path,
        default=SOURCE.parent,
        help="folder holding HI-Small_Trans.csv and HI-Small_Patterns.txt",
    )
    p.add_argument("--part", choices=["val", "test"], default="val")
    p.add_argument("--weights", type=Path, default=None)
    p.add_argument("--config", type=Path, default=C1_CONFIG)
    p.add_argument(
        "--out",
        type=Path,
        default=None,
        help="default: eval/reports/l1-aml-<part>-<git>/",
    )
    p.add_argument("--resamples", type=int, default=RESAMPLES)
    p.add_argument("--seed", type=int, default=BOOTSTRAP_SEED)
    p.add_argument(
        "--skip-train-b1", action="store_true", help="do not re-check B1 on train"
    )
    args = p.parse_args(argv)

    if args.part == "test":
        return _refuse(
            "this harness never reads the test part: the test result is opened once, "
            "through ekyc.registry.read_sealed (eval-plan §1.1)."
        )
    if args.resamples < 1:
        return _refuse("--resamples must be at least 1")
    source = args.data / SOURCE.name
    patterns_file = args.data / PATTERNS_FILE
    for needed in (source, patterns_file):
        if not needed.is_file():
            return _refuse(f"{needed} not found (data/download/ibm_aml.py)")

    c1 = load_c1(args.config)
    if c1.threshold is None:
        return _refuse("the C1 config has no threshold")
    model = load_model(
        c1,
        args.weights or weights_dir(),
        CheckThreshold(direction="higher_is_riskier", threshold=None),
    )
    if not isinstance(model, AmlModel):
        return _refuse(f"the model {c1.run} is unavailable: {', '.join(model.reasons)}")

    manifest = load_manifest()
    fx = load_fx()
    train_b1 = None
    if not args.skip_train_b1:
        # first, and freed, so train and val are never held together
        train_b1 = b1_on(load_part(source, manifest, "train"), fx)
    history = None
    if model.lookback_days:
        # a multi-day model reads the train days before val (labels never used)
        train = load_part(source, manifest, "train")
        lo = train["at"].max().normalize() - pd.Timedelta(days=model.lookback_days - 2)
        history = train[train["at"] >= lo].drop(columns="is_laundering")
        del train
    part = load_part(source, manifest, args.part)  # the other parts are not held

    x = inputs(
        part, fx, graph=model.uses_graph, days=model.lookback_days, history=history
    )
    y = part["is_laundering"].to_numpy()
    score = model.score(x)
    groups = part["from_account"].astype(str).to_numpy()
    days = part["at"].dt.normalize().to_numpy().astype("datetime64[D]").astype(np.int64)
    core = evaluate(
        y,
        score,
        x[list(RULES)].to_numpy().sum(axis=1).astype(np.float64),
        groups,
        threshold=c1.threshold,
        seed=args.seed,
        resample_count=args.resamples,
    )
    extras = (
        evaluate_extras(  # the same seed: the same resamples, so paired with `core`
            y,
            score,
            groups,
            days,
            pattern_labels(part, load_patterns(patterns_file)),
            threshold=c1.threshold,
            seed=args.seed,
            resample_count=args.resamples,
        )
    )
    check = None
    if train_b1 is not None:
        check = cast(
            B1TrainCheck,  # `b1_on` gives these keys
            {
                **train_b1,
                "reference": B1_TRAIN_REFERENCE,
                "matches": train_b1["flagged"] == B1_TRAIN_REFERENCE["flagged"]
                and train_b1["caught"] == B1_TRAIN_REFERENCE["caught"],
            },
        )
    git = _git()
    frozen = manifest["parts"][args.part]
    summary: Summary = {
        **core,
        "numbers": core["numbers"] | extras["numbers"],
        "c1_alerts": extras["c1_alerts"],
        "patterns": extras["patterns"],
        "run_id": f"l1-aml-{args.part}-{git}",
        "sources": {
            "dataset": "IBM AML HI-Small (AMLworld), HI-Small_Trans.csv",
            "csv_bytes": source.stat().st_size,
            "split": f"{manifest.get('name')} {manifest.get('version')}",
            "manifest_file": MANIFEST.name,
            "manifest_sha256": file_sha256(MANIFEST),
            "part": args.part,
            "part_range": [frozen["start"], frozen["end"]],
            "model": model.model_version,
            "model_sha256": c1.model_sha256,
            "fx_sha256": fx_sha256(),
            "c1_threshold": c1.threshold,
            "c1_config": _shown(args.config),
            "bootstrap": {
                "seed": args.seed,
                "resamples": args.resamples,
                "level": LEVEL,
                "groups": "from_account",
            },
            "git": git,
        },
        "b1_train_check": check,
    }
    out = args.out or MANIFEST.parents[2] / "eval" / "reports" / summary["run_id"]
    out.mkdir(parents=True, exist_ok=True)
    (out / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    (out / "report.md").write_text(markdown(summary), encoding="utf-8")
    sys.stdout.write(json.dumps(summary["numbers"], indent=2) + "\n")
    sys.stderr.write(f"wrote {out}\n")
    return 0
