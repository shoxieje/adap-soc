"""L1 #4 forgery / recapture: FRG-1 at the serving thresholds on forgery-split-v2.

    uv run --directory backend python ../eval/l1/forgery.py --part val --out <file.json>

Every row is scored through the check's own model path (`Forgery.predict_probs`) after its
SHA-256 is verified, twice: `served`, with the card corners found by `detect_card` as in
production, and `labelled_corners`, straightened by the manifest's quad (the whole image for a
row that is already a cropped card) as training evaluated it (the experiment-log numbers). The gap between them is the card detector's cost. Nothing is chosen here: the serving cut (`threshold`, a
fail) and the hard cut (`hard_threshold`, a hard fail) come from `thresholds.yaml`. Rates are
reported with 1,000 whole-document resamples (a document's captures are not independent).
BPCER is genuine cards flagged (the false-alarm rate); APCER is attacks passed.

`val` is the rehearsal. `test` is read once, at the final checkpoint.
"""

import argparse
import csv
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image

from ekyc.checks.document.forgery import Forgery
from ekyc.checks.document.forgery_features import attack_score
from ekyc.eval.metrics import at_threshold, bootstrap_document_rows
from ekyc.policy.thresholds import load_thresholds
from ekyc.timing import Timer

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "data" / "manifests" / "forgery-split-v2.csv"
SEED = 20261205


def rates(
    y: np.ndarray, s: np.ndarray, groups: np.ndarray, cut: float
) -> dict[str, object]:
    def point(yy: np.ndarray, ss: np.ndarray) -> tuple[float, float]:
        op = at_threshold(yy, ss, cut, "higher_is_riskier")
        return 1 - op.recall, op.false_alarm_rate  # APCER, BPCER

    apcer, bpcer = point(y, s)
    draws = [
        point(y[ix], s[ix])
        for ix in bootstrap_document_rows(groups, seed=SEED, resamples=1000)
        if y[ix].any() and (~y[ix]).any()
    ]
    a, b = np.array(draws).T
    return {
        "threshold": cut,
        "apcer": apcer,
        "apcer_ci95": [float(np.quantile(a, 0.025)), float(np.quantile(a, 0.975))],
        "bpcer": bpcer,
        "bpcer_ci95": [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))],
        "attacks": int(y.sum()),
        "genuine": int((~y).sum()),
    }


def auc(y: np.ndarray, s: np.ndarray) -> float:
    order = np.argsort(s, kind="mergesort")
    ranks = np.empty(len(s))
    ranks[order] = np.arange(1, len(s) + 1)
    for v in np.unique(s):  # ties share their mean rank
        tie = s == v
        ranks[tie] = ranks[tie].mean()
    pos = int(y.sum())
    return float((ranks[y].sum() - pos * (pos + 1) / 2) / (pos * (len(y) - pos)))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val", "test"], default="val")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cfg = load_thresholds().checks["forgery"]
    assert cfg.threshold is not None and cfg.hard_threshold is not None
    rows = [
        r
        for r in csv.DictReader(MANIFEST.open(encoding="utf-8"))
        if r["split"] == args.part
    ]
    model = Forgery()
    kept: list[dict[str, str]] = []
    scores: list[float] = []
    labelled: list[float] = []
    errors: Counter[str] = Counter()
    start = time.monotonic()
    for n, r in enumerate(rows, 1):
        path = ROOT / "data" / r["path"]
        try:
            data = path.read_bytes()
            if hashlib.sha256(data).hexdigest() != r["sha256"]:
                raise ValueError("sha256 mismatch")
            with Image.open(path) as im:
                rgb = im.convert("RGB")
            w, h = rgb.size
            # A row without a quad is already a cropped card: its corners are the image's.
            quad = (
                tuple((float(x), float(y)) for x, y in json.loads(r["quad"]))
                if r["quad"]
                else ((0.0, 0.0), (w, 0.0), (w, h), (0.0, h))
            )
            served = attack_score(model.predict_probs(rgb, Timer()))
            corners = attack_score(model.predict_probs(rgb, Timer(), quad=quad))
            scores.append(served)
            labelled.append(corners)
            kept.append(r)
        except (OSError, ValueError) as e:
            errors[type(e).__name__] += 1
        if n % 500 == 0:
            print(f"forgery {n}/{len(rows)}", file=sys.stderr, flush=True)  # noqa: T201
    y = np.array([r["label"] != "genuine" for r in kept])
    s = np.array(scores)
    g = np.array([f"{r['source']}:{r['doc_id']}" for r in kept])
    out: dict[str, object] = {
        "component": "#4 forgery",
        "model": model.model_version,
        "part": args.part,
        "rows": len(rows),
        "scored": len(kept),
        "errors": dict(errors),
        "roc_auc": auc(y, s),
        "serving": rates(y, s, g, cfg.threshold),
        "hard": rates(y, s, g, cfg.hard_threshold),
        "by_source": {
            src: {**rates(y[m], s[m], g[m], cfg.threshold), "roc_auc": auc(y[m], s[m])}
            for src in sorted({r["source"] for r in kept})
            if (m := np.array([r["source"] == src for r in kept])).any()
            and y[m].any()
            and (~y[m]).any()
        },
        "by_attack": {
            lab: float(
                np.mean(s[np.array([r["label"] == lab for r in kept])] >= cfg.threshold)
            )
            for lab in ("edit", "recapture")
        },
        "labelled_corners": {
            "roc_auc": auc(y, np.array(labelled)),
            "serving": rates(y, np.array(labelled), g, cfg.threshold),
            "hard": rates(y, np.array(labelled), g, cfg.hard_threshold),
        },
        "wall_seconds": round(time.monotonic() - start, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out))  # noqa: T201
    if errors:
        print(f"unreadable or altered rows: {dict(errors)}", file=sys.stderr)  # noqa: T201
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
