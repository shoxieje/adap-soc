"""Prepare watermarked development probes; no training or holdout images are read."""

import hashlib
import io
import json
import sys
from pathlib import Path

from PIL import Image, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data"))

from document_type_render import negative, photograph  # noqa: E402


def main() -> None:
    samples = ROOT / "data/generated/demo-samples"
    out = samples / "release-canaries"
    out.mkdir(parents=True, exist_ok=True)
    front = (samples / "ok/front.jpg").read_bytes()
    back = (samples / "ok/back.jpg").read_bytes()

    def jpeg(image: Image.Image) -> bytes:
        stream = io.BytesIO()
        image.save(stream, format="JPEG", quality=95)
        return stream.getvalue()

    other = photograph(
        negative(20261204, None, "loyalty", None), 20261204, "flat", False
    )
    with Image.open(io.BytesIO(front)) as image:
        blurred = jpeg(image.convert("RGB").filter(ImageFilter.GaussianBlur(20)))
    probes = [
        ("front", "front", front, "ready", "DOCUMENT_SUPPORTED"),
        ("back", "back", back, "ready", "DOCUMENT_SUPPORTED"),
        ("wrong-side", "front", back, "retake", "WRONG_DOCUMENT_SIDE"),
        ("unsupported", "front", jpeg(other), "unsupported", "DOCUMENT_UNSUPPORTED"),
        ("blur", "front", blurred, "retake", "CARD_BLURRED"),
        (
            "blank",
            "front",
            jpeg(Image.new("RGB", (1200, 800), "white")),
            "retake",
            "CARD_NOT_FOUND",
        ),
    ]
    manifest = []
    for name, side, data, action, code in probes:
        filename = f"{name}.jpg"
        (out / filename).write_bytes(data)
        manifest.append(
            {
                "name": name,
                "side": side,
                "file": filename,
                "sha256": hashlib.sha256(data).hexdigest(),
                "action": action,
                "code": code,
            }
        )
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(
        f"Prepared {len(manifest)} development upload canaries in {out.relative_to(ROOT)}"
    )


if __name__ == "__main__":
    main()
