"""Download the pretrained person-check models into data/weights/ (D-038 layout).

    uv run --directory backend python ../data/download/face_models.py

- `insightface/buffalo_l/`: SCRFD `det_10g.onnx` (faces + five landmarks) and ArcFace
  `w600k_r50.onnx` (512-d embedding), for #5, #6 and #9. Licence: InsightFace's pretrained
  models are for non-commercial research only (a course project qualifies).
- `minifasnet/v2/`: Silent-Face MiniFASNetV2 as ONNX (yakhyo/face-anti-spoofing, Apache-2.0,
  converted from minivision-ai/Silent-Face-Anti-Spoofing, Apache-2.0), for #6 passive.
- `communityforensics/vit-s-384/`: CommunityForensics ViT-S, an AI-generated-image detector
  (MIT), for #7 (report-only).

Each file is checked against the SHA-256 the checks pin (`ekyc/checks/person/`); a mismatch
stops the script and leaves nothing behind. Each run directory gets a `manifest.json` (source,
licence, hashes). Never commit the files (data/README.md).
"""

import hashlib
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

WEIGHTS = Path(__file__).resolve().parents[1] / "weights"

MODELS = [
    {
        "dir": "insightface/buffalo_l",
        "url": "https://github.com/deepinsight/insightface/releases/download/v0.7/buffalo_l.zip",
        "licence": "InsightFace pretrained models: non-commercial research only",
        "files": {
            "det_10g.onnx": "5838f7fe053675b1c7a08b633df49e7af5495cee0493c7dcf6697200b85b5b91",
            "w600k_r50.onnx": "4c06341c33c2ca1f86781dab0e829f88ad5b64be9fba56e56bc9ebdefc619e43",
        },
    },
    {
        "dir": "minifasnet/v2",
        "url": "https://github.com/yakhyo/face-anti-spoofing/releases/download/weights/MiniFASNetV2.onnx",
        "licence": "Apache-2.0 (yakhyo/face-anti-spoofing; Silent-Face-Anti-Spoofing)",
        "files": {
            "MiniFASNetV2.onnx": "b32929adc2d9c34b9486f8c4c7bc97c1b69bc0ea9befefc380e4faae4e463907",
        },
    },
    {
        "dir": "communityforensics/vit-s-384",
        # pinned to a commit: the repo replaced its weights in July 2026
        "url": "https://huggingface.co/buildborderless/CommunityForensics-DeepfakeDet-ViT/resolve/ac6ee457bea904a373065754107451793b56db00/onnx/model.onnx",
        "licence": "MIT (CommunityForensics, Park & Owens, CVPR 2025)",
        "files": {
            "model.onnx": "a42c7d740fbb345ba9a26d469b22f301d73089ce3c6da993877ed2b6965a8ba1",
        },
    },
]


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _fetch(model: dict) -> None:
    dest = WEIGHTS / model["dir"]
    files: dict[str, str] = model["files"]
    if all((dest / n).is_file() and _sha256(dest / n) == h for n, h in files.items()):
        print(f"have     {model['dir']}")
        return
    print(f"download {model['url']}\nlicence  {model['licence']}")
    WEIGHTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=WEIGHTS) as tmp:
        got = Path(tmp) / Path(model["url"]).name
        urllib.request.urlretrieve(model["url"], got)
        if got.suffix == ".zip":
            with zipfile.ZipFile(got) as z:
                for member in z.namelist():
                    if Path(member).name in files:
                        (Path(tmp) / Path(member).name).write_bytes(z.read(member))
        for name, expected in files.items():
            actual = _sha256(Path(tmp) / name)
            if actual != expected:
                raise SystemExit(f"{name}: sha256 {actual}, expected {expected}")
        dest.mkdir(parents=True, exist_ok=True)
        for name in files:
            shutil.move(str(Path(tmp) / name), str(dest / name))
    manifest = {"source": model["url"], "licence": model["licence"], "sha256": files}
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"saved    {dest}")


def main() -> int:
    for model in MODELS:
        _fetch(model)
    return 0


if __name__ == "__main__":
    sys.exit(main())
