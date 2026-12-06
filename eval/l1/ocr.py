"""L1 #2 OCR: field accuracy and character error rate on synthetic CCCD specimens, against B0.

    uv run --directory backend python ../eval/l1/ocr.py --part val --out <file.json>

Cards are rendered fresh by `gen_cccd` (own layout, MẪU / SPECIMEN watermark, no portrait),
seeded by the part, so the rehearsal (`val`) and the final run (`test`) never share a card.
The ground truth is the generated fields. Our OCR is the check's own engine and extractor; B0
is Tesseract `vie+eng` (tessdata_fast, `data/weights/tesseract/`, `--psm 6`) given the same
front end (card straightened, red watermark suppressed) and the same extractor, so the
comparison is the text recognizer alone. Names compare Unicode-NFC and
case-insensitively; CER is edit distance over the truth's length. No value is logged.

Synthetic cards only: MIDV-500 and phone captures are not measured here.
"""

import argparse
import dataclasses
import io
import json
import random
import subprocess
import sys
import tempfile
import time
import unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

import numpy as np
from PIL import Image

from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.ocr import (
    OnnxOCREngine,
    RuleBasedRegexExtractor,
    TextLine,
    _straighten_card,
    _suppress_red_overlay,
)
from ekyc.timing import Timer

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "data"))
from gen_cccd import (  # type: ignore[import-not-found]  # noqa: E402
    generate_fields,
    render,
)

TESSDATA = ROOT / "data" / "weights" / "tesseract"
AS_OF = date(2026, 12, 5)


def norm(s: str) -> str:
    return " ".join(unicodedata.normalize("NFC", s).casefold().split())


def edits(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        new = [i]
        for j, cb in enumerate(b, 1):
            new.append(min(row[j] + 1, new[-1] + 1, row[j - 1] + (ca != cb)))
        row = new
    return row[-1]


def tesseract_lines(img: Image.Image) -> list[TextLine]:
    card = _straighten_card(img, detect_card(img).quad)
    clean = Image.fromarray(_suppress_red_overlay(np.asarray(card, dtype=np.uint8)))
    with tempfile.NamedTemporaryFile(suffix=".png") as f:
        clean.save(f.name)
        text = subprocess.run(
            [
                "tesseract",
                f.name,
                "-",
                "--tessdata-dir",
                str(TESSDATA),
                "-l",
                "vie+eng",
                "--psm",
                "6",
            ],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    return [
        TextLine(text=line, confidence=1.0)
        for line in text.splitlines()
        if line.strip()
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", choices=["val", "test"], default="val")
    parser.add_argument("--cards", type=int, default=200)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    engine = OnnxOCREngine()
    readers = {
        "ours": lambda im: engine.extract_lines(im, Timer()),
        "b0_tesseract": tesseract_lines,
    }
    exact: dict[str, Counter[str]] = {k: Counter() for k in readers}
    dist: dict[str, Counter[str]] = {k: Counter() for k in readers}
    all_ok: Counter[str] = Counter()
    chars: Counter[str] = Counter()
    seconds: dict[str, float] = dict.fromkeys(readers, 0.0)
    start = time.monotonic()
    for i in range(args.cards):
        truth = dataclasses.asdict(
            generate_fields(random.Random(f"ocr-l1-{args.part}-{i}"), AS_OF)
        )
        buf = io.BytesIO()
        render(
            generate_fields(random.Random(f"ocr-l1-{args.part}-{i}"), AS_OF), None, None
        ).save(buf, "JPEG", quality=92)
        img = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
        for name, read in readers.items():
            t = time.perf_counter()
            fields, _ = RuleBasedRegexExtractor.parse_lines(read(img))
            seconds[name] += time.perf_counter() - t
            ok = True
            for k, v in truth.items():
                a, b = norm(v), norm(fields.get(k, ""))
                exact[name][k] += a == b
                dist[name][k] += edits(a, b)
                ok &= a == b
                if name == "ours":
                    chars[k] += len(a)
            all_ok[name] += ok
    out = {
        "component": "#2 OCR",
        "model": engine.version,
        "part": args.part,
        "cards": args.cards,
        "dataset": "fresh gen_cccd specimens, own layout, watermark, no portrait",
        "readers": {
            name: {
                "all_fields_exact": all_ok[name],
                "fields": {
                    k: {
                        "exact": exact[name][k],
                        "cer": dist[name][k] / max(chars[k], 1),
                    }
                    for k in chars
                },
                "seconds_per_card": seconds[name] / args.cards,
            }
            for name in readers
        },
        "wall_seconds": round(time.monotonic() - start, 1),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(out, ensure_ascii=False))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
