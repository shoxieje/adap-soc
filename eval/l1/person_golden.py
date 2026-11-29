"""Golden person set v1 and the pretrained models' baselines on it (#6 passive liveness, #7 deepfake).

    uv run --directory backend --with pyarrow python ../eval/l1/person_golden.py build    # writes the manifest once
    uv run --directory backend --with pyarrow python ../eval/l1/person_golden.py score    # val printed, test sealed

Liveness (#6 passive, MiniFASNetV2 behind SCRFD, the check's own path): CelebA-Spoof test
images (Zhang et al. 2020, non-commercial research, mirror Ar4ikov/celebA_spoof), five shards
spread over the test split. Labels live / spoof; the mirror carries no subject id and no spoof
type, so rows are split by a hash of the file name and resampled one by one.

Deepfake (#7, CommunityForensics ViT-S, report-only): generated = DeepFake-Faces-Stimuli
(Stable Diffusion Realistic Vision 5.1 portraits, MIT); real = one photo per validation
identity of LFW and of face-celeb-vi (identity-disjoint from every tuning set).

Each row: item, task, source, ref, sha256 of the image bytes, label (1 = attack), split.
Split = sha256('golden-person-v1:' + group)[0] < 128 -> val, else test. Val chooses, test
reports, once.
"""

import csv
import glob
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from ekyc.checks.person.deepfake import COMMUNITY_FORENSICS, Deepfake
from ekyc.checks.person.faces import InsightFace
from ekyc.checks.person.spoof import MiniFASNet
from ekyc.eval.metrics import (
    at_threshold,
    bootstrap_ci,
    false_alarm_rate_at_recall,
    recall_at_false_alarm_rate,
)
from ekyc.timing import Timer

REPO = Path(__file__).resolve().parents[2]
RAW = REPO / "data" / "raw"
GOLD = RAW / "golden"
MANIFEST = REPO / "data" / "manifests" / "golden-person-v1.csv"
OUT = REPO / "data" / "weights" / "eval-2026-11-22" / "golden"
VERSION = "golden-person-v1"
FIELDS = ["item", "task", "source", "ref", "sha256", "label", "split"]
SEED = 20261122


def _split(group: str) -> str:
    return (
        "val"
        if hashlib.sha256(f"{VERSION}:{group}".encode()).digest()[0] < 128
        else "test"
    )


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build() -> None:
    import pyarrow.parquet as pq

    if MANIFEST.exists():
        raise SystemExit(f"{MANIFEST.name} exists: a golden set is never rewritten")
    rows = []
    for f in sorted(glob.glob(str(GOLD / "celeba-spoof" / "*.parquet"))):
        t = pq.read_table(f)
        for i, x in enumerate(t.to_pylist()):
            name = x["Filepath"]["path"]
            rows.append(
                {
                    "item": f"csp:{name}",
                    "task": "liveness",
                    "source": "celeba-spoof",
                    "ref": f"{Path(f).name}#{i}",
                    "sha256": _sha(x["Filepath"]["bytes"]),
                    "label": int(x["Class"] == "spoof"),
                    "split": _split(name),
                }
            )
    for p in sorted((GOLD / "sd-faces").glob("*.png")):
        rows.append(
            {
                "item": f"sd:{p.name}",
                "task": "deepfake",
                "source": "deepfake-faces-stimuli",
                "ref": p.relative_to(RAW).as_posix(),
                "sha256": _sha(p.read_bytes()),
                "label": 1,
                "split": _split(p.name),
            }
        )
    for faces, split_file in (
        ("lfw", "lfw-identity-split-v1.json"),
        ("face-celeb-vi", "face-celeb-vi-split-v1.json"),
    ):
        ids = json.loads((REPO / "data" / "manifests" / split_file).read_text())[
            "identities"
        ]
        for ident, g in sorted(ids.items()):
            if g != "validation":
                continue
            pics = sorted((RAW / faces / ident).glob("*.jpg")) + sorted(
                (RAW / faces / ident).glob("*.png")
            )
            if pics:
                p = pics[0]
                rows.append(
                    {
                        "item": f"{faces}:{ident}",
                        "task": "deepfake",
                        "source": faces,
                        "ref": p.relative_to(RAW).as_posix(),
                        "sha256": _sha(p.read_bytes()),
                        "label": 0,
                        "split": _split(ident),
                    }
                )
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    summary: dict[str, int] = {}
    for r in rows:
        k = f"{r['task']}/{r['split']}/{r['source']}/{'attack' if r['label'] else 'bona fide'}"
        summary[k] = summary.get(k, 0) + 1
    print(json.dumps(dict(sorted(summary.items())), indent=1))
    print("manifest sha256", _sha(MANIFEST.read_bytes()))


def _image(ref: str, cache: dict) -> Image.Image:
    if "#" in ref:
        import pyarrow.parquet as pq

        f, i = ref.split("#")
        if f not in cache:
            cache.clear()
            cache[f] = (
                pq.read_table(GOLD / "celeba-spoof" / f).column("Filepath").to_pylist()
            )
        return Image.open(io.BytesIO(cache[f][int(i)]["bytes"])).convert("RGB")
    return Image.open(RAW / ref).convert("RGB")


def _metrics(
    y: np.ndarray, s: np.ndarray, direction: str, threshold: float | None
) -> dict:
    """Attacks positive. AUC by tie-averaged ranks; operating points from the shared harness."""
    risk = s if direction == "higher_is_riskier" else -s
    order = np.argsort(risk)
    sorted_risk = risk[order]
    edges = np.flatnonzero(
        np.concatenate(([True], sorted_risk[1:] != sorted_risk[:-1], [True]))
    )
    ranks = np.empty(len(s), dtype=np.float64)
    ranks[order] = np.repeat((edges[:-1] + edges[1:] + 1) / 2.0, np.diff(edges))
    pos = y == 1
    auc = (ranks[pos].sum() - pos.sum() * (pos.sum() + 1) / 2) / (
        pos.sum() * (~pos).sum()
    )
    out = {
        "n": len(y),
        "attacks": int(pos.sum()),
        "bona_fide": int((~pos).sum()),
        "roc_auc": float(auc),
    }
    op = false_alarm_rate_at_recall(y, s, 0.95, direction)  # APCER 5%
    out["bpcer_at_apcer_5pct"] = {
        "threshold": op.threshold,
        "bpcer": op.false_alarm_rate,
    }
    for b in (0.01, 0.05):
        op = recall_at_false_alarm_rate(y, s, b, direction)
        out[f"apcer_at_bpcer_{int(b * 100)}pct"] = {
            "threshold": op.threshold,
            "apcer": 1 - op.recall,
        }
    if threshold is not None:
        op = at_threshold(y, s, threshold, direction)
        ci = {
            "apcer": bootstrap_ci(
                lambda yy, ss: float(
                    (
                        (ss[yy] < threshold)
                        if direction == "higher_is_riskier"
                        else (ss[yy] >= threshold)
                    ).mean()
                ),
                y,
                s,
                seed=SEED,
            ),
            "bpcer": bootstrap_ci(
                lambda yy, ss: float(
                    (
                        (ss[~yy] >= threshold)
                        if direction == "higher_is_riskier"
                        else (ss[~yy] < threshold)
                    ).mean()
                ),
                y,
                s,
                seed=SEED,
            ),
        }
        out["at_threshold"] = {
            "threshold": threshold,
            "apcer": 1 - op.recall,
            "bpcer": op.false_alarm_rate,
            "ci95": {k: [c.lower, c.upper] for k, c in ci.items()},
        }
    return out


def score() -> None:
    rows = list(csv.DictReader(MANIFEST.open(encoding="utf-8")))
    OUT.mkdir(parents=True, exist_ok=True)
    engine, spoof, fake = InsightFace(), MiniFASNet(), Deepfake()
    t = Timer()
    cache: dict = {}
    scores = []
    no_face = {"val": 0, "test": 0}
    for n, r in enumerate(rows):
        img = _image(r["ref"], cache)
        if r["task"] == "liveness":
            faces = engine.detect(img, t)
            if not faces:
                no_face[r["split"]] += (
                    1  # the check returns error (no face): reviewed, never a pass
                )
                s = 0.0
            else:
                face = max(faces, key=lambda f: f.area)
                s = spoof.p_real(img, face, t)
        else:
            s = fake.p_fake(img, t)
        scores.append(s)
        if n % 500 == 0:
            print(n, "/", len(rows), flush=True)
    res: dict = {
        "manifest_sha256": _sha(MANIFEST.read_bytes()),
        "no_face": no_face,
        "models": {"liveness": spoof.version, "deepfake": COMMUNITY_FORENSICS.version},
    }
    for task, direction in (
        ("liveness", "higher_is_safer"),
        ("deepfake", "higher_is_riskier"),
    ):
        for split in ("val", "test"):
            idx = [
                i
                for i, r in enumerate(rows)
                if r["task"] == task and r["split"] == split
            ]
            y = np.array([int(rows[i]["label"]) for i in idx])
            s = np.array([scores[i] for i in idx])
            thr = 0.5  # the models' own default cut: p(real) >= 0.5 live, p(fake) >= 0.5 generated
            m = _metrics(y, s, direction, thr)
            if task == "liveness" and split == "val":
                chosen = m["bpcer_at_apcer_5pct"]["threshold"]
            if task == "liveness" and split == "test":
                m["at_val_chosen"] = _metrics(y, s, direction, chosen)["at_threshold"]
            if task == "deepfake":
                src = np.array([rows[i]["source"] for i in idx])
                m["flagged_at_0.5_by_source"] = {
                    k: float((s[src == k] >= 0.5).mean()) for k in sorted(set(src))
                }
            res[f"{task}/{split}"] = m
    (OUT / "val.json").write_text(
        json.dumps({k: v for k, v in res.items() if not k.endswith("/test")}, indent=2)
    )
    (OUT / "test.sealed.json").write_text(
        json.dumps({k: v for k, v in res.items() if k.endswith("/test")}, indent=2)
    )
    np.save(OUT / "scores.npy", np.array(scores))
    print(
        json.dumps({k: v for k, v in res.items() if not k.endswith("/test")}, indent=1)
    )


if __name__ == "__main__":
    {"build": build, "score": score}[sys.argv[1]]()
