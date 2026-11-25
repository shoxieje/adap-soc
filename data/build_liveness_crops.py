"""Face crops for fine-tuning #6 passive liveness (LIVE-1), from CelebA-Spoof TRAIN and VALID.

    uv run --directory backend --with pyarrow python ../data/build_liveness_crops.py [--workers 8]

Source: the HF mirror `Ar4ikov/celebA_spoof` (train and valid parquet shards in
`data/raw/celeba-spoof/{train,valid}/`; non-commercial research). The golden person set (our
evaluation set) is built from the TEST shards only; CelebA-Spoof's train and test subjects are
disjoint, and every image here is also checked by the SHA-256 of its bytes against
`golden-person-v1.csv`: an overlap stops the script.

Each image goes through the check's own path: SCRFD at 320 px (`Liveness`'s engine), the largest
face, the box grown 2.7 times (`spoof.spoof_crop`'s geometry), saved at 224 x 224 (JPEG q95)
in `data/generated/liveness-crops-v1/<split>/`. Rows without a face are listed, not cropped.
Writes `data/manifests/liveness-crops-v1.csv`: path, split, shard, label (1 = spoof), sha256,
face. Never commit the crops (data/README.md).
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

DATA = Path(__file__).resolve().parent
RAW = DATA / "raw" / "celeba-spoof"
OUT = DATA / "generated" / "liveness-crops-v1"
MANIFEST = DATA / "manifests" / "liveness-crops-v1.csv"
GOLDEN = DATA / "manifests" / "golden-person-v1.csv"
SIZE = 224
SCALE = 2.7


def _crop(img, face, size: int = SIZE, scale: float = SCALE):  # type: ignore[no-untyped-def]
    """`spoof.spoof_crop`'s geometry at `size`: the box grown `scale` times, shifted (not
    clipped) at the image edge."""
    from PIL import Image

    x1, y1, x2, y2 = face.box
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    s = min((img.height - 1) / bh, (img.width - 1) / bw, scale)
    w, h = bw * s, bh * s
    left = min(max(0.0, x1 + bw / 2 - w / 2), img.width - 1 - w)
    top = min(max(0.0, y1 + bh / 2 - h / 2), img.height - 1 - h)
    return img.crop((int(left), int(top), int(left + w) + 1, int(top + h) + 1)).resize(
        (size, size), Image.Resampling.BILINEAR
    )


def _shard(args: tuple[str, str]) -> list[dict[str, str]]:
    split, name = args
    import pyarrow.parquet as pq
    from PIL import Image

    from ekyc.checks.person.faces import InsightFace
    from ekyc.timing import Timer

    out_dir = OUT / split
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = name.split(".")[0]
    done = OUT / "_rows" / f"{split}_{stem}.json"  # a finished shard is not redone
    if done.exists():
        rows_done: list[dict[str, str]] = json.loads(done.read_text())
        return rows_done
    engine, t = InsightFace(input_size=320), Timer()
    # streamed in small batches: a whole shard is ~450 MB of image bytes
    batches = pq.ParquetFile(RAW / split / name).iter_batches(
        batch_size=64, columns=["Filepath", "Class"]
    )
    pairs = (
        (cell, cls)
        for b in batches
        for cell, cls in zip(
            b.column("Filepath").to_pylist(), b.column("Class").to_pylist(), strict=True
        )
    )
    rows = []
    for i, (cell, cls) in enumerate(pairs):
        data = cell["bytes"]
        sha = hashlib.sha256(data).hexdigest()
        img = Image.open(io.BytesIO(data)).convert("RGB")
        faces = engine.detect(img, t)
        path = ""
        if faces:
            path = f"generated/liveness-crops-v1/{split}/{stem}_{i:05d}.jpg"
            _crop(img, faces[0]).save(DATA / path, quality=95)
        rows.append(
            {
                "path": path,
                "split": split,
                "shard": stem,
                "label": "1" if cls == "spoof" else "0",
                "sha256": sha,
                "face": "1" if faces else "0",
            }
        )
    done.parent.mkdir(parents=True, exist_ok=True)
    done.write_text(json.dumps(rows))
    return rows


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--workers", type=int, default=2)
    a = p.parse_args()
    jobs = [
        (split, f.name)
        for split in ("train", "valid")
        for f in sorted((RAW / split).glob("*.parquet"))
    ]
    with GOLDEN.open(encoding="utf-8") as f:
        golden = {r["sha256"] for r in csv.DictReader(f)}
    rows: list[dict[str, str]] = []
    with ProcessPoolExecutor(a.workers) as pool:
        for n, part in enumerate(pool.map(_shard, jobs), 1):
            rows += part
            sys.stdout.write(f"{n}/{len(jobs)} shards, {len(rows)} images\n")
            sys.stdout.flush()
    overlap = sum(r["sha256"] in golden for r in rows)
    if overlap:
        sys.exit(f"{overlap} images are also in the golden person set: stop")
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    sys.stdout.write(f"wrote {MANIFEST} ({len(rows)} rows, 0 overlap with golden)\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
