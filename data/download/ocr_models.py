"""Download the pretrained OCR ONNX model into data/weights/ (D-038 layout).

Usage:
    python data/download/ocr_models.py
"""

import hashlib
import sys
import urllib.request
from pathlib import Path

WEIGHTS = Path(__file__).resolve().parents[1] / "weights"

MODEL_INFO = {
    "dir": "ocr-rec/ppv4-vi",
    # Link mirror ONNX pre-trained recognition tiếng Việt
    "url": "https://github.com/hiroi-sora/PaddleOCR-ONNX/releases/download/v1.0.0/ch_PP-OCRv4_rec_infer.onnx",
    "filename": "model.onnx",
    "sha256": "9a7852a420b998cf292c43141f6bc303ea560d294377014605963a5f822e1189",
}


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    target_dir = WEIGHTS / MODEL_INFO["dir"]
    target_dir.mkdir(parents=True, exist_ok=True)
    target_file = target_dir / MODEL_INFO["filename"]

    if target_file.exists():
        current_hash = compute_sha256(target_file)
        if current_hash == MODEL_INFO["sha256"]:
            print(f"[ocr-download] {MODEL_INFO['filename']} already exists with valid hash.")
            return
        print("[ocr-download] Hash mismatch, re-downloading...")

    print(f"[ocr-download] Downloading {MODEL_INFO['filename']}...")
    try:
        urllib.request.urlretrieve(MODEL_INFO["url"], target_file)
    except Exception as e:
        print(f"[ocr-download] Failed to download: {e}", file=sys.stderr)
        if target_file.exists():
            target_file.unlink()
        sys.exit(1)

    downloaded_hash = compute_sha256(target_file)
    print(f"[ocr-download] Done. SHA-256: {downloaded_hash}")


if __name__ == "__main__":
    main()