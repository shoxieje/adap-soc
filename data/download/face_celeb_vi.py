"""Download a Vietnamese face set into data/raw/face-celeb-vi/ and freeze its identity split.

    uv run --directory backend --with pyarrow python ../data/download/face_celeb_vi.py

`fptudsc/face-celeb-vietnamese` on Hugging Face: 8,557 photos of 224 Vietnamese public figures
(singers, actors, beauty queens), scraped from nguoinoitieng.tv; ungated, no application
(D-036); the card says Apache-2.0, which covers the packaging, not the photos: research use,
like LFW. It checks #5 / #9 thresholds on the faces our applicants have (LFW is mostly not
Asian; data.md §5).

Pinned to a commit and the file's SHA-256. Each identity is a folder named by a hash of its
label, so no name is on disk or in the manifest: `<id>/<n>.jpg`. The split puts each identity
in `tuning` or `validation` (50 / 50) by a seeded hash; written once to
data/manifests/face-celeb-vi-split-v1.json, a rerun checks it. Never commit the images.
"""

import hashlib
import io
import json
import sys
import urllib.request
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image

REV = "f441ef4626fbbdc9d6a0b93ca27cae3f543c1b46"
URL = (
    "https://huggingface.co/datasets/fptudsc/face-celeb-vietnamese/resolve/"
    f"{REV}/data/train-00000-of-00001-e97e83ad56524b9c.parquet"
)
SHA256 = "a00e42fec79b4ba82d60b16362c5b0fe395d2b6ce343ba5ffac455489496b57f"
LICENCE = "Card: Apache-2.0 (packaging); photos scraped from the web: research use"
DATA = Path(__file__).resolve().parents[1]
DEST = DATA / "raw" / "face-celeb-vi"
ARCHIVE = DATA / "raw" / "face-celeb-vi.parquet"
MANIFEST = DATA / "manifests" / "face-celeb-vi-split-v1.json"
SEED = "face-celeb-vi-split-v1"
GROUPS = ("tuning", "validation")


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def folder(label: str) -> str:
    return "vi" + hashlib.sha256(f"{SEED}:{label}".encode()).hexdigest()[:10]


def group(identity: str) -> str:
    return GROUPS[hashlib.sha256(f"{SEED}:group:{identity}".encode()).digest()[0] % 2]


def main() -> int:
    print(f"licence: {LICENCE}\ninto:    {DEST}")
    if not ARCHIVE.is_file():
        ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
        tmp = ARCHIVE.with_suffix(".part")
        urllib.request.urlretrieve(URL, tmp)
        tmp.replace(ARCHIVE)
    sha = _sha256(ARCHIVE)
    if sha != SHA256:
        print(f"sha256 {sha}, expected {SHA256}", file=sys.stderr)
        return 1
    if not DEST.is_dir():
        table = pq.read_table(ARCHIVE)
        seen: dict[str, int] = {}
        for row in table.to_pylist():
            ident = folder(row["label"])
            n = seen.get(ident, 0) + 1
            seen[ident] = n
            (DEST / ident).mkdir(parents=True, exist_ok=True)
            data = row["image"]["bytes"]
            out = DEST / ident / f"{n:04d}.jpg"
            if data[:3] == b"\xff\xd8\xff":  # already JPEG: keep the bytes
                out.write_bytes(data)
            else:
                Image.open(io.BytesIO(data)).convert("RGB").save(
                    out, "JPEG", quality=95
                )
    people = sorted(p.name for p in DEST.iterdir() if p.is_dir())
    split = {
        "version": "face-celeb-vi-split-v1",
        "source": {"file": ARCHIVE.name, "url": URL, "sha256": sha},
        "rule": f"sha256('{SEED}:group:<id>')[0] % 2 -> {list(GROUPS)}",
        "identities": {p: group(p) for p in people},
    }
    counts = {g: sum(v == g for v in split["identities"].values()) for g in GROUPS}
    split["counts"] = counts
    if MANIFEST.is_file():
        frozen = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if (
            frozen["identities"] != split["identities"]
            or frozen["source"]["sha256"] != sha
        ):
            print(
                f"{MANIFEST.name} differs from this download: not rewritten",
                file=sys.stderr,
            )
            return 1
        print(f"{MANIFEST.name} matches")
    else:
        MANIFEST.parent.mkdir(parents=True, exist_ok=True)
        MANIFEST.write_text(json.dumps(split, indent=1) + "\n")
        print(f"wrote {MANIFEST.name}")
    print(f"{len(people)} identities: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
