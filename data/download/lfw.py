"""Download LFW into data/raw/lfw/ and freeze the face identity split (data.md §2, D-029).

    uv run --directory backend python ../data/download/lfw.py

LFW (Labeled Faces in the Wild, UMass Amherst; research use) from the figshare mirror that
scikit-learn uses. Prints the SHA-256 of the archive.

The split puts every identity in exactly one group, by a seeded hash of its name, so it never
changes when the file order does: `tuning` (thresholds for #5, #6, #9; portraits of the cards
#4 trains on), `validation` (applicants that set L2 targets), `final` (the v1.0 applicant set).
Written once to data/manifests/lfw-identity-split-v1.json; a rerun checks it, never rewrites it.
Never commit the images.
"""

import hashlib
import json
import sys
import tarfile
import urllib.request
from pathlib import Path

URL = "https://ndownloader.figshare.com/files/5976018"  # lfw.tgz
LICENCE = "LFW: research use (http://vis-www.cs.umass.edu/lfw/)"
DATA = Path(__file__).resolve().parents[1]
DEST = DATA / "raw" / "lfw"
ARCHIVE = DATA / "raw" / "lfw.tgz"
MANIFEST = DATA / "manifests" / "lfw-identity-split-v1.json"
SEED = "lfw-identity-split-v1"
GROUPS = ("tuning", "tuning", "validation", "final")  # 50 / 25 / 25 by identity


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def group(identity: str) -> str:
    digest = hashlib.sha256(f"{SEED}:{identity}".encode()).digest()
    return GROUPS[digest[0] % len(GROUPS)]


def main() -> int:
    print(f"licence: {LICENCE}\ninto:    {DEST}")
    if not ARCHIVE.is_file():
        tmp = ARCHIVE.with_suffix(".part")
        ARCHIVE.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(URL, headers={"User-Agent": "dataset-fetch/1.0"})
        with urllib.request.urlopen(req, timeout=600) as r, tmp.open("wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
        tmp.replace(ARCHIVE)
    sha = _sha256(ARCHIVE)
    print(f"lfw.tgz sha256 {sha}")
    if not DEST.is_dir():
        with tarfile.open(ARCHIVE) as t:  # extracts to data/raw/lfw/<name>/<name>_0001.jpg
            t.extractall(ARCHIVE.parent, filter="data")
    people = sorted(p.name for p in DEST.iterdir() if p.is_dir())
    split = {
        "version": "lfw-identity-split-v1",
        "source": {"file": "lfw.tgz", "url": URL, "sha256": sha},
        "rule": f"sha256('{SEED}:<identity>')[0] % 4 -> {list(GROUPS)}",
        "identities": {name: group(name) for name in people},
    }
    counts = {g: sum(1 for v in split["identities"].values() if v == g) for g in set(GROUPS)}
    split["counts"] = dict(sorted(counts.items()))
    if MANIFEST.is_file():
        frozen = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if frozen["identities"] != split["identities"] or frozen["source"]["sha256"] != sha:
            print(f"{MANIFEST.name} differs from this download: not rewritten", file=sys.stderr)
            return 1
        print(f"{MANIFEST.name} matches")
    else:
        MANIFEST.write_text(json.dumps(split, indent=1, ensure_ascii=False) + "\n")
        print(f"wrote {MANIFEST.name}")
    print(f"{len(people)} identities: {split['counts']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
