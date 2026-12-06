"""L1 #6 passive liveness and #7 deepfake on golden-person-v1, at the serving cut points.

    uv run --directory backend --with pyarrow python ../eval/l1/person.py --part val --out <file.json>

Only the rows of `--part` are read (`val`, the rehearsal; `test` once, at the final
checkpoint). Liveness runs the check's own path: SCRFD at 320 px, the largest face, LIVE-1 at
the `thresholds.yaml` cut; MiniFASNetV2 at its default 0.5 is the baseline. A row with no face
counts as refused (a live face rejected, a spoof stopped), as the check routes it to review.
Deepfake (report-only, R2b) is CommunityForensics at 0.5. APCER = attacks passed, BPCER =
bona fide refused; 95% intervals from 1,000 row resamples (the mirror has no subject id).
Rows from `face-celeb-vi/` load from `--vi-faces` when the faces live elsewhere; every such
file is checked against the manifest SHA-256.
"""

import argparse
import csv
import hashlib
import json
import sys
import time
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import numpy as np
import numpy.typing as npt
from PIL import Image

from ekyc.checks.person.deepfake import Deepfake
from ekyc.checks.person.faces import InsightFace
from ekyc.checks.person.spoof import Live1, MiniFASNet
from ekyc.eval.metrics import at_threshold, bootstrap_ci
from ekyc.policy.thresholds import load_thresholds
from ekyc.timing import Timer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "eval" / "l1"))
from person_golden import MANIFEST  # noqa: E402
from person_golden import _image as golden_image  # noqa: E402

SEED = 20261205


def rates(
    y: np.ndarray, s: np.ndarray, cut: float, direction: str
) -> dict[str, object]:
    """y = 1 for an attack. Returns APCER, BPCER with 95% intervals."""

    def metric(
        which: str,
    ) -> Callable[[npt.NDArray[np.bool_], npt.NDArray[np.float64]], float]:
        def f(yy: npt.NDArray[np.bool_], ss: npt.NDArray[np.float64]) -> float:
            op = at_threshold(yy, ss, cut, direction)  # type: ignore[arg-type]
            return 1 - op.recall if which == "apcer" else op.false_alarm_rate

        return f

    out: dict[str, object] = {
        "threshold": cut,
        "attacks": int(y.sum()),
        "bona_fide": int((~y).sum()),
    }
    for which in ("apcer", "bpcer"):
        c = bootstrap_ci(metric(which), y, s, seed=SEED)
        out[which] = c.point
        out[f"{which}_ci95"] = [c.lower, c.upper]
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val", "test"], default="val")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--vi-faces", type=Path, default=ROOT / "data" / "raw" / "face-celeb-vi"
    )
    args = parser.parse_args()

    def image(r: dict[str, str]) -> Image.Image:
        if not r["ref"].startswith("face-celeb-vi/"):
            return golden_image(r["ref"], cache)
        data = (args.vi_faces / r["ref"].removeprefix("face-celeb-vi/")).read_bytes()
        if hashlib.sha256(data).hexdigest() != r["sha256"]:
            raise ValueError(f"sha256 mismatch: {r['item']}")
        return Image.open(BytesIO(data)).convert("RGB")

    th = load_thresholds().checks
    rows = [
        r
        for r in csv.DictReader(MANIFEST.open(encoding="utf-8"))
        if r["split"] == args.part
    ]
    engine, live1, mini, fake = (
        InsightFace(input_size=320),
        Live1(),
        MiniFASNet(),
        Deepfake(),
    )
    cache: dict[str, object] = {}
    scores: dict[str, list[tuple[bool, float]]] = {
        "live1": [],
        "minifasnet": [],
        "deepfake": [],
    }
    counts: Counter[str] = Counter()
    start = time.monotonic()
    for r in rows:
        img = image(r)
        attack = r["label"] == "1"
        if r["task"] == "liveness":
            faces = engine.detect(img, Timer())
            if not faces:
                counts["liveness_no_face"] += 1
                scores["live1"].append((attack, 0.0))
                scores["minifasnet"].append((attack, 0.0))
                continue
            face = max(faces, key=lambda f: f.area)
            scores["live1"].append((attack, live1.p_real(img, face, Timer())))
            scores["minifasnet"].append((attack, mini.p_real(img, face, Timer())))
        else:
            scores["deepfake"].append((attack, fake.p_fake(img, Timer())))
    cut6 = th["liveness"].threshold
    cut7 = th["deepfake"].threshold
    assert cut6 is not None and cut7 is not None

    def arr(k: str) -> tuple[np.ndarray, np.ndarray]:
        y, s = zip(*scores[k], strict=True)
        return np.array(y), np.array(s)

    out = {
        "component": "#6 liveness, #7 deepfake",
        "part": args.part,
        "rows": len(rows),
        "counts": dict(counts),
        "live1": rates(*arr("live1"), cut6, "higher_is_safer"),
        "minifasnet_baseline": rates(*arr("minifasnet"), 0.5, "higher_is_safer"),
        "deepfake": rates(*arr("deepfake"), cut7, "higher_is_riskier"),
        "models": {
            "live1": live1.version,
            "minifasnet": mini.version,
            "deepfake": fake.model_version,
        },
        "wall_seconds": round(time.monotonic() - start, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
