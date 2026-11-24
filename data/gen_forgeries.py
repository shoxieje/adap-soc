"""Synthetic CCCD forgeries for #4 (FRG-1): genuine cards and digitally edited ones (M1).

    uv run --directory backend python ../data/gen_forgeries.py [--limit N]

One card per `tuning` identity of data/manifests/lfw-identity-split-v1.json (data.md: cards that
train or tune #4 use tuning identities only), from `gen_cccd` (our own layout, with the
"MẪU / SPECIMEN – SYNTHETIC" watermark). Each identity gives one genuine card and one edited
card; the edit type rotates over:

- `portrait_swap`: another tuning identity's photo pasted over the portrait, slightly off in
  position and scale, with a soft edge;
- `field_edit`: one value (ID number, name, date of birth or expiry) covered with a patch of the
  background colour and retyped, a little off in size and position;
- `inpaint_rewrite`: the value's line filled from the card above and below it, then retyped.

Both classes take the same path: rendered, saved as JPEG at quality 95, reopened, (edited,)
saved again at a random quality in [80, 95]. So the compression history alone does not give
the label away; the edit's artifacts do. The capture simulation (perspective, blur, light) is
applied at training time to every source alike.

Writes data/generated/forgery-synth/<label>/<attack>/<identity>.jpg and index.csv next to them.
Deterministic: one seeded generator per identity.
"""

import argparse
import csv
import hashlib
import io
import json
import random
import sys
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_cccd import SIZE, _font, generate_fields, render  # noqa: E402

DATA = Path(__file__).resolve().parent
SPLIT = DATA / "manifests" / "lfw-identity-split-v1.json"
LFW = DATA / "raw" / "lfw"
OUT = DATA / "generated" / "forgery-synth"
AS_OF = date(2026, 11, 21)
SEED = "forgery-synth-v1"
ATTACKS = ("portrait_swap", "field_edit", "inpaint_rewrite")
PORTRAIT_BOX = (32, 96, 232, 346)  # gen_cccd.render
# value rows of gen_cccd.render: (field, y of the value line)
ROWS = {"id_number": 112, "full_name": 174, "dob": 236, "expiry_date": 422}


def _rng(identity: str) -> random.Random:
    return random.Random(hashlib.sha256(f"{SEED}:{identity}".encode()).digest())


def _jpeg(img: Image.Image, quality: int) -> Image.Image:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def _portrait(identity: str) -> Path:
    return sorted((LFW / identity).glob("*.jpg"))[0]


def portrait_swap(card: Image.Image, donor: Path, rng: random.Random) -> Image.Image:
    x0, y0, x1, y1 = PORTRAIT_BOX
    scale = rng.uniform(0.94, 1.06)
    w, h = round((x1 - x0) * scale), round((y1 - y0) * scale)
    face = Image.open(donor).convert("RGB").resize((w, h))
    dx, dy = rng.randint(-4, 4), rng.randint(-4, 4)
    cx, cy = (x0 + x1) // 2 + dx, (y0 + y1) // 2 + dy
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rectangle([3, 3, w - 4, h - 4], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(rng.uniform(0.8, 2.5)))
    out = card.copy()
    out.paste(face, (cx - w // 2, cy - h // 2), mask)
    return out


def _new_value(field: str, value: str, rng: random.Random) -> str:
    """A plausible different value for the field, same shape."""
    if field == "id_number":
        i = rng.randrange(6, 12)  # the serial part
        return value[:i] + str((int(value[i]) + rng.randint(1, 9)) % 10) + value[i + 1 :]
    if field in ("dob", "expiry_date") and value[:2].isdigit():
        day = (int(value[:2]) + rng.randint(1, 20)) % 28 + 1
        return f"{day:02d}" + value[2:]
    if field == "expiry_date":  # "Không thời hạn": the edit adds an expiry date
        return f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/{rng.randint(2030, 2045)}"
    if field == "full_name":
        parts = value.split()
        other = rng.choice(["AN", "BÌNH", "CƯỜNG", "DŨNG", "HUY", "LINH", "NAM", "TÂM"])
        return " ".join([*parts[:-1], other if other != parts[-1] else "PHÚC"])
    raise ValueError(f"no edit for {field}={value!r}")


def _retype(out: Image.Image, field: str, value: str, rng: random.Random) -> Image.Image:
    draw = ImageDraw.Draw(out)
    font = _font(None, rng.choice([21, 22, 22, 23]))
    shade = rng.randint(0, 35)
    draw.text((260 + rng.randint(-2, 2), ROWS[field] + rng.randint(-2, 2)), value,
              fill=(shade, shade + 8, shade), font=font)  # fmt: skip
    return out


def field_edit(card: Image.Image, fields: dict[str, str], rng: random.Random) -> Image.Image:
    field = rng.choice(sorted(ROWS))
    y = ROWS[field]
    out = card.copy()
    bg = card.getpixel((250, y + 12))
    jitter = tuple(max(0, min(255, c + rng.randint(-6, 6))) for c in bg)  # type: ignore[union-attr]
    ImageDraw.Draw(out).rectangle([258, y - 2, 258 + rng.randint(300, 560), y + 28], fill=jitter)
    return _retype(out, field, _new_value(field, fields[field], rng), rng)


def inpaint_rewrite(card: Image.Image, fields: dict[str, str], rng: random.Random) -> Image.Image:
    """The value's line rebuilt from the blank right edge of the same line (a crude
    content-aware fill: background and shading continue, the text is gone), then retyped."""
    field = rng.choice(sorted(ROWS))
    y = ROWS[field]
    out = card.copy()
    x1 = 258 + rng.randint(300, 560)
    edge = card.crop((SIZE[0] - 30, y - 2, SIZE[0] - 6, y + 30))
    out.paste(edge.resize((x1 - 258, 32), Image.Resampling.BICUBIC), (258, y - 2))
    region = out.crop((256, y - 4, x1 + 2, y + 32)).filter(ImageFilter.GaussianBlur(0.8))
    out.paste(region, (256, y - 4))
    return _retype(out, field, _new_value(field, fields[field], rng), rng)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--limit", type=int, help="first N tuning identities only (a quick run)")
    a = p.parse_args()
    split = json.loads(SPLIT.read_text(encoding="utf-8"))["identities"]
    tuning = sorted(name for name, g in split.items() if g == "tuning")
    if a.limit:
        tuning = tuning[: a.limit]
    rows = []
    for n, identity in enumerate(tuning):
        rng = _rng(identity)
        fields = generate_fields(rng, AS_OF)
        card = _jpeg(render(fields, _portrait(identity), None), 95)
        attack = ATTACKS[n % len(ATTACKS)]
        if attack == "portrait_swap":
            donor = rng.choice([t for t in tuning if t != identity])
            edited = portrait_swap(card, _portrait(donor), rng)
        elif attack == "field_edit":
            edited = field_edit(card, fields.__dict__, rng)
        else:
            edited = inpaint_rewrite(card, fields.__dict__, rng)
        for label, kind, img in (("genuine", "none", card), ("edit", attack, edited)):
            path = OUT / label / kind / f"{identity}.jpg"
            path.parent.mkdir(parents=True, exist_ok=True)
            img.save(path, "JPEG", quality=rng.randint(80, 95))
            rows.append({"path": path.relative_to(DATA).as_posix(), "label": label,
                         "attack_type": kind, "identity": identity})  # fmt: skip
        if (n + 1) % 500 == 0:
            print(f"{n + 1}/{len(tuning)}", flush=True)
    with (OUT / "index.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "attack_type", "identity"])
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} images ({len(tuning)} identities) in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
