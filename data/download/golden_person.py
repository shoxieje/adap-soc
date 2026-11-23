"""Download the golden person set v1 into data/raw/golden/ (data/manifests/golden-person-v1.csv).

    uv run --directory backend python ../data/download/golden_person.py

Fetches the two external datasets referenced by `eval/l1/person_golden.py`:
- CelebA-Spoof test subset (5 parquet shards from `Ar4ikov/celebA_spoof` on Hugging Face;
  Zhang et al. 2020, non-commercial research only — never commit or redistribute).
- DeepFake-Faces-Stimuli (316 Stable Diffusion portraits from `LucaCorvitto/DeepFake-Faces-Stimuli`
  on Hugging Face, MIT).

Every downloaded file is checked against its pinned SHA-256 (the 5 shards here, and each
DeepFake-Faces-Stimuli image against `data/manifests/golden-person-v1.csv`). Files already on disk
with a matching hash are skipped, so reruns resume cleanly.

The real-face half of the deepfake task comes from `data/raw/lfw/` and `data/raw/face-celeb-vi/`;
run `data/download/lfw.py` and `data/download/face_celeb_vi.py` if those are not present yet.
"""

import csv
import hashlib
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

DATA = Path(__file__).resolve().parents[1]
RAW = DATA / "raw"
DEST = RAW / "golden"
MANIFEST = DATA / "manifests" / "golden-person-v1.csv"
USER_AGENT = "dataset-fetch/1.0"

CELEBA_REV = "75d572409e3906fa1703198ca3239bcc4e311fd3"
CELEBA_URL = f"https://huggingface.co/datasets/Ar4ikov/celebA_spoof/resolve/{CELEBA_REV}/data/{{name}}"
CELEBA_SHARDS: dict[str, str] = {
    "test-00000-of-00065-614c441fff1726c6.parquet": "853213b086e6b4518ace6ec6311bdcd4ccee3e842bcd263ad2a772c7ab644a6e",
    "test-00016-of-00065-5784b7ffc3290ddb.parquet": "49f8f3b9614a92a4f1e0c5529a92ca7b7485ae3eaf8b45273cba126837a1a4f9",
    "test-00032-of-00065-4aa5aed45782cf09.parquet": "ec98d563ff8dbf721f2975225de9f2ea5af616fecdfc46a13f319fcf0f38195d",
    "test-00048-of-00065-71fe4c08f95a3bf3.parquet": "ab5ec22ec429ccbde97fe0ace5e5a97b1413f8cd343face571dac5d87085ca0f",
    "test-00064-of-00065-00ef56a019f34b55.parquet": "83657444f81bf148e3dd414ee5ca60d6cb5d7a4f0aa5dc4cd638720f2b806c14",
}

SD_FACES_REV = "28bd8dc650b0fa436205c93a7261855130f3009e"
SD_FACES_URL = f"https://huggingface.co/datasets/LucaCorvitto/DeepFake-Faces-Stimuli/resolve/{SD_FACES_REV}/generated/{{name}}"

LICENCES = (
    "CelebA-Spoof (Ar4ikov/celebA_spoof): non-commercial research only — never redistribute",
    "DeepFake-Faces-Stimuli (LucaCorvitto/DeepFake-Faces-Stimuli): MIT",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _fetch(url: str, dest: Path, expected_sha256: str) -> str:
    if dest.is_file() and _sha256(dest) == expected_sha256:
        return "cached"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=600) as r, tmp.open("wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
                h.update(block)
        got = h.hexdigest()
        if got != expected_sha256:
            raise RuntimeError(f"{dest.name}: sha256 {got}, expected {expected_sha256}")
        tmp.replace(dest)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    return "downloaded"


def main() -> int:
    for line in LICENCES:
        print(f"licence: {line}")
    print(f"into:    {DEST}")

    if not MANIFEST.is_file():
        print(f"missing manifest: {MANIFEST}", file=sys.stderr)
        return 1

    # 1. CelebA-Spoof test shards
    spoof_dir = DEST / "celeba-spoof"
    for name, expected in CELEBA_SHARDS.items():
        status = _fetch(CELEBA_URL.format(name=name), spoof_dir / name, expected)
        print(f"  celeba-spoof/{name}: {status}")

    # 2. DeepFake-Faces-Stimuli images listed in the frozen manifest
    with MANIFEST.open(encoding="utf-8") as fh:
        sd_rows = [
            r for r in csv.DictReader(fh) if r["source"] == "deepfake-faces-stimuli"
        ]
    if not sd_rows:
        print(f"no deepfake-faces-stimuli rows in {MANIFEST}", file=sys.stderr)
        return 1

    dest_root = DEST.resolve()
    targets: list[tuple[str, Path, str]] = []
    for row in sd_rows:
        dest = (RAW / row["ref"]).resolve()
        if not dest.is_relative_to(dest_root):
            print(f"ref escapes {DEST}: {row['ref']}", file=sys.stderr)
            return 1
        targets.append((SD_FACES_URL.format(name=dest.name), dest, row["sha256"]))

    downloaded = 0
    cached = 0
    errors: list[str] = []
    pool = ThreadPoolExecutor(max_workers=8)
    try:
        futures = {
            pool.submit(_fetch, url, dest, sha): dest.name for url, dest, sha in targets
        }
        for fut in as_completed(futures):
            name = futures[fut]
            try:
                status = fut.result()
            except Exception as exc:
                errors.append(f"{name}: {exc}")
                for pending in futures:
                    pending.cancel()
                break
            if status == "downloaded":
                downloaded += 1
            else:
                cached += 1
    finally:
        pool.shutdown(wait=not errors, cancel_futures=bool(errors))

    if errors:
        for msg in errors:
            print(f"error: {msg}", file=sys.stderr)
        return 1
    print(
        f"  sd-faces: {len(sd_rows)} verified ({downloaded} downloaded, {cached} cached)"
    )

    # 3. Remind about the real-face sets used by the deepfake task
    missing = [
        (name, script)
        for name, script in (("lfw", "lfw.py"), ("face-celeb-vi", "face_celeb_vi.py"))
        if not (RAW / name).is_dir()
    ]
    for name, script in missing:
        print(
            f"note: data/raw/{name}/ not found — also run data/download/{script} for deepfake real faces"
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
