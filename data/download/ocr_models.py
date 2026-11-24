"""Download the pretrained OCR ONNX models into data/weights/ (D-038 layout).

    uv run --directory backend python ../data/download/ocr_models.py

- `ocr-1/ppocrv3-viesvtr-v7/det.onnx`: PaddleOCR PP-OCRv3 DBNet text detector
  (monkt/paddleocr-onnx, Apache-2.0, pinned to commit 7b02d0a3).
- `ocr-1/ppocrv3-viesvtr-v7/viesvtr_v7.onnx`: VieSVTR v7 Vietnamese + English
  single-pass CTC text-line recogniser (ngocthua830/viesvtr, UIT MLCV lab,
  CC-BY-NC-4.0, pinned to commit 61bcfb92; VietOCR 229-character charset).

Each file is downloaded into a temporary directory, verified against the SHA-256
pinned in `backend/ekyc/models.yaml`, and moved atomically into place. A mismatch
aborts and leaves nothing behind. Writes `manifest.json` (source, licence, hashes).
Never commit weights (data/README.md).
"""

import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

WEIGHTS = Path(__file__).resolve().parents[1] / "weights"

MODEL = {
    "dir": "ocr-1/ppocrv3-viesvtr-v7",
    "files": {
        "det.onnx": {
            "url": (
                "https://huggingface.co/monkt/paddleocr-onnx/resolve/"
                "7b02d0a30a07ba2b92ad1ff5a8941ae2c633de65/detection/v3/det.onnx"
            ),
            "licence": "Apache-2.0 (PaddleOCR PP-OCRv3 via monkt/paddleocr-onnx)",
            "sha256": "ee40e80071ba3a320d4efda75f3e22047a7d049e9bf7bcaaf9daea23fc21b935",
        },
        "viesvtr_v7.onnx": {
            "url": (
                "https://huggingface.co/ngocthua830/viesvtr/resolve/"
                "61bcfb92a1010a01b8d7ed59961419667abe655f/weights/viesvtr_v7.onnx"
            ),
            "licence": "CC-BY-NC-4.0 (VieSVTR v7, MLCV lab UIT; academic/non-commercial use)",
            "sha256": "da8dc9cac938472d97373e7eb88768e7e4e98300c4c4687c3766fbcb29d36b5e",
        },
    },
}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch() -> None:
    dest = WEIGHTS / str(MODEL["dir"])
    files: dict[str, dict[str, str]] = MODEL["files"]  # type: ignore[assignment]
    if all(
        (dest / name).is_file() and _sha256(dest / name) == meta["sha256"]
        for name, meta in files.items()
    ):
        print(f"have     {MODEL['dir']}")
        return

    WEIGHTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WEIGHTS) as tmp:
        tmp_dir = Path(tmp)
        for name, meta in files.items():
            url = meta["url"]
            expected = meta["sha256"]
            print(f"download {url}\nlicence  {meta['licence']}")
            got = tmp_dir / name
            urllib.request.urlretrieve(url, got)
            actual = _sha256(got)
            if actual != expected:
                raise SystemExit(f"{name}: sha256 {actual}, expected {expected}")

        dest.mkdir(parents=True, exist_ok=True)
        for name in files:
            shutil.move(str(tmp_dir / name), str(dest / name))

    manifest = {
        "sources": {name: meta["url"] for name, meta in files.items()},
        "licences": {name: meta["licence"] for name, meta in files.items()},
        "sha256": {name: meta["sha256"] for name, meta in files.items()},
    }
    (dest / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    print(f"saved    {dest}")


def main() -> int:
    _fetch()
    return 0


if __name__ == "__main__":
    sys.exit(main())
