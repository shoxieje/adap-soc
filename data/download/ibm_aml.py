"""Download IBM Transactions for AML, HI-Small only, into data/raw/ibm-aml/ (data.md §1.1).

    uv run --directory backend --group data python ../data/download/ibm_aml.py

Needs a Kaggle API token in ~/.kaggle/kaggle.json (Kaggle > Settings > API > Create token).
Prints the licence and the SHA-256 of each file, and fails when `HI-Small_Trans.csv` is not the
file the split was frozen from (the hash in `data/manifests/ibmaml-hismall-split-v1.json`).
Never commit the files (data/README.md).
"""

import hashlib
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

DATASET = "ealtman2019/ibm-transactions-for-anti-money-laundering-aml"
FILES = ["HI-Small_Trans.csv", "HI-Small_Patterns.txt"]
LICENCE = "CDLA-Sharing-1.0 (https://cdla.dev/sharing-1-0/)"
DATA = Path(__file__).resolve().parents[1]
DEST = DATA / "raw" / "ibm-aml"
MANIFEST = DATA / "manifests" / "ibmaml-hismall-split-v1.json"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    kaggle = shutil.which("kaggle")
    if kaggle is None:
        print("kaggle CLI not found: run with `uv run --group data`", file=sys.stderr)
        return 2
    print(f"dataset: {DATASET}\nlicence: {LICENCE}\ninto:    {DEST}")
    DEST.mkdir(parents=True, exist_ok=True)
    source = json.loads(MANIFEST.read_text(encoding="utf-8"))["source"]
    frozen = {source["file"]: source["sha256"]}
    for name in FILES:
        target = DEST / name
        if target.is_file():
            print(f"have     {name}")
        else:
            subprocess.run(
                [kaggle, "datasets", "download", "-d", DATASET, "-f", name, "-p", str(DEST)],
                check=True,
            )
            packed = DEST / f"{name}.zip"
            if packed.is_file():  # kaggle zips large files
                with zipfile.ZipFile(packed) as z:
                    z.extract(name, DEST)
                packed.unlink()
            if not target.is_file():
                print(f"kaggle left no {name} in {DEST}", file=sys.stderr)
                return 1
        digest = _sha256(target)
        print(f"sha256   {name}: {digest}  ({target.stat().st_size:,} bytes)")
        if frozen.get(name, digest) != digest:
            print(
                f"{name} is not the file the split was frozen from "
                f"(expected {frozen[name]}): delete it and run again",
                file=sys.stderr,
            )
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
