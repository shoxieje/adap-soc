"""L1 #6: a LIVE-1 run against the served MiniFASNetV2 on the golden person set VAL rows.

    uv run --directory backend --with pyarrow python ../eval/l1/liveness_val.py --run r01

Only `split == val` rows of golden-person-v1 are read (test is sealed). Both models see the
check's own path: SCRFD at 320 px, the largest face. A row with no face is an error for the
applicant: a live face refused (BPCER) or a spoof stopped (not an APCER), the end-to-end view;
the conditional view (faces found only) is reported too. LIVE-1 uses the threshold chosen on
CelebA-Spoof valid (its manifest); MiniFASNetV2 is shown at its default 0.5 and at its own best
balanced point on this same set (an optimistic baseline). Acceptance: APCER <= 10% and
BPCER <= 10% end to end. 95% intervals: 1,000 bootstrap resamples of rows.
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import numpy as np
import onnxruntime as ort

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "eval" / "l1"))
sys.path.insert(0, str(REPO / "data"))
import person_golden as pg  # noqa: E402
from build_liveness_crops import _crop  # noqa: E402

from ekyc.checks.document.train import roc_auc  # noqa: E402
from ekyc.checks.person.faces import InsightFace  # noqa: E402
from ekyc.checks.person.spoof import MiniFASNet  # noqa: E402
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402

MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
BAR = 0.10


def _rates(live: np.ndarray, s: np.ndarray, thr: float) -> tuple[float, float]:
    accepted = s >= thr
    return float(accepted[live == 0].mean()), float((~accepted)[live == 1].mean())


def _ci(live: np.ndarray, s: np.ndarray, thr: float) -> dict[str, list[float]]:
    rng = np.random.default_rng(pg.SEED)
    a, b = [], []
    for _ in range(1000):
        i = rng.integers(0, len(s), len(s))
        x, y = _rates(live[i], s[i], thr)
        a.append(x)
        b.append(y)
    return {
        "apcer": [float(np.quantile(a, 0.025)), float(np.quantile(a, 0.975))],
        "bpcer": [float(np.quantile(b, 0.025)), float(np.quantile(b, 0.975))],
    }


def report(
    live: np.ndarray, s: np.ndarray, face: np.ndarray, thr: float
) -> dict[str, object]:
    end = np.where(face, s, -1.0)  # no face: never accepted
    apcer, bpcer = _rates(live, end, thr)
    ca, cb = _rates(live[face], s[face], thr)
    return {
        "threshold": thr,
        "roc_auc": roc_auc(1 - live, -end),
        "apcer": apcer,
        "bpcer": bpcer,
        "ci95": _ci(live, end, thr),
        "conditional": {"apcer": ca, "bpcer": cb},
        "passes_bar": apcer <= BAR and bpcer <= BAR,
    }


def best_point(live: np.ndarray, s: np.ndarray) -> float:
    best, thr = 2.0, 0.5
    for c in np.unique(s):
        a, b = _rates(live, s, c)
        if max(a, b) < best:
            best, thr = max(a, b), float(c)
    return thr


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--run", required=True)
    a = p.parse_args()
    run_dir = weights_dir() / "LIVE-1" / a.run
    man = json.loads((run_dir / "manifest.json").read_text())
    thr = man["valid"]["balanced_point"]["threshold"]
    sess = ort.InferenceSession(
        str(run_dir / "model.onnx"), providers=["CPUExecutionProvider"]
    )
    with pg.MANIFEST.open(encoding="utf-8") as f:
        rows = [
            r
            for r in csv.DictReader(f)
            if r["split"] == "val" and r["task"] == "liveness"
        ]
    eng, mini, t, cache = InsightFace(input_size=320), MiniFASNet(), Timer(), {}
    live = np.array([0 if r["label"] == "1" else 1 for r in rows])
    s_new, s_old, face, lat = [], [], [], []
    for r in rows:
        img = pg._image(r["ref"], cache)
        faces = eng.detect(img, t)
        face.append(bool(faces))
        if not faces:
            s_new.append(0.0)
            s_old.append(0.0)
            continue
        x = (np.asarray(_crop(img, faces[0]), dtype=np.float32) / 255.0 - MEAN) / STD
        t0 = time.perf_counter()
        (probs,) = sess.run(
            None, {sess.get_inputs()[0].name: x.transpose(2, 0, 1)[None]}
        )
        lat.append(time.perf_counter() - t0)
        s_new.append(float(np.asarray(probs).reshape(-1)[1]))
        s_old.append(mini.p_real(img, faces[0], t))
    fa = np.array(face)
    sn, so = np.array(s_new), np.array(s_old)
    out = {
        "rows": len(rows),
        "spoof": int((live == 0).sum()),
        "live": int((live == 1).sum()),
        "no_face": int((~fa).sum()),
        f"LIVE-1/{a.run}": report(live, sn, fa, thr)
        | {"ms_p50": 1000 * float(np.median(lat))},
        "minifasnet/v2 at 0.5": report(live, so, fa, 0.5),
        "minifasnet/v2 at its best point here": report(
            live, so, fa, best_point(live[fa], so[fa])
        ),
    }
    (run_dir / "golden_val.json").write_text(json.dumps(out, indent=2) + "\n")
    sys.stdout.write(json.dumps(out, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
