"""Build the prepared applicants the demo can pick instead of the camera ("Dùng hồ sơ mẫu").

Cards from `gen_cccd` (MẪU watermark, our own layout) rendered exactly as `gen_forgeries`
renders a genuine card; faces from LFW, the public research set FRG-1 and the face checks
already use (D-036), never a team member or a citizen; the edited card from `gen_forgeries`.
Generated faces were tried first and the deepfake check rightly calls them fake. Each sample is a folder the API reads when `DEMO_SAMPLES_DIR` points here:

    <id>/front.jpg  <id>/back.jpg  <id>/face/000.jpg ... (looking straight)

Run from data/:  uv run python build_demo_samples.py --out generated/demo-samples
"""

import argparse
import io
import random
from datetime import date
from pathlib import Path

from gen_cccd import SIZE, WATERMARK, _font, generate_fields, render
from gen_forgeries import field_edit
from PIL import Image, ImageDraw

AS_OF = date(2026, 11, 25)
LFW = Path(__file__).parent / "raw" / "lfw"
# Picked by scoring candidates with the real checks: forgery 0.20, face match 0.64, deepfake 0.0
PERSON, OTHER = "Abdullah_Gul", "Adam_Sandler"


def _back(seed: str) -> Image.Image:
    """The back in the front's own layout (FRG-1 scores both sides and knows this layout)."""
    w, h = SIZE
    card = Image.new("RGB", SIZE, (236, 242, 236))
    d = ImageDraw.Draw(card)
    d.rectangle([(0, 0), (w, 64)], fill=(40, 70, 60))
    d.text(
        (24, 32),
        "THẺ MẪU THỬ NGHIỆM eKYC",
        fill="white",
        font=_font(None, 26),
        anchor="lm",
    )
    box = (32, 96, 232, 346)
    d.rectangle(box, fill=(200, 210, 200))
    d.rectangle(box, outline=(40, 70, 60), width=2)
    rng = random.Random(seed)
    rows = [
        ("Đặc điểm nhận dạng / Identification", "Nốt ruồi dưới mắt trái"),
        (
            "Ngày cấp / Date of issue",
            f"{rng.randint(1, 28):02d}/{rng.randint(1, 12):02d}/2021",
        ),
        ("Nơi cấp / Issued by", "Cơ quan cấp (mẫu)"),
        ("Nơi thường trú / Residence", "Mã tỉnh 001"),
        ("Mã thẻ / Card code", f"{rng.randint(10**8, 10**9 - 1)}"),
        ("Mẫu / Specimen", "Không dùng thật"),
    ]
    for i, (lbl, val) in enumerate(rows):
        y = 92 + i * 62
        d.text((260, y), lbl, fill=(80, 90, 80), font=_font(None, 15))
        d.text((260, y + 20), val, fill=(10, 20, 10), font=_font(None, 22))
    mark = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    ImageDraw.Draw(mark).text(
        (w // 2, h // 2),
        WATERMARK,
        fill=(220, 30, 30, 150),
        font=_font(None, 44),
        anchor="mm",
    )
    return Image.alpha_composite(
        card.convert("RGBA"), mark.rotate(18, center=(w // 2, h // 2))
    ).convert("RGB")


def _face_frames(face: Path, out: Path, n: int = 12) -> None:
    out.mkdir(parents=True, exist_ok=True)
    img = Image.open(face).convert("RGB").resize((480, 480))
    for i in range(n):  # a still face, as the frames of a short clip
        img.save(out / f"{i:03d}.jpg", quality=92)


def _card(seed: str, portrait: Path) -> Image.Image:
    # as gen_forgeries renders a genuine card: JPEG 95 once, then the camera's JPEG
    buf = io.BytesIO()
    render(generate_fields(random.Random(seed), AS_OF), portrait, None).save(
        buf, "JPEG", quality=95
    )
    return Image.open(io.BytesIO(buf.getvalue())).convert("RGB")


def build(out: Path, lfw: Path) -> None:
    person = sorted((lfw / PERSON).glob("*.jpg"))
    other = sorted((lfw / OTHER).glob("*.jpg"))
    if len(person) < 2 or not other:
        raise SystemExit(f"need {PERSON} (2+ photos) and {OTHER} in {lfw}")
    samples = {
        # id: (card seed, portrait on the card, face on camera, a line of the card edited)
        "ok": ("demo-ok", person[0], person[1], False),
        "face": ("demo-face", person[0], other[0], False),
        "forged": ("demo-ok", person[0], person[1], True),
        # same face and the same clean single-face clip as "ok", another card number
        "duplicate": ("demo-duplicate", person[0], person[1], False),
    }
    for sid, (seed, portrait, face, edited) in samples.items():
        d = out / sid
        d.mkdir(parents=True, exist_ok=True)
        card = _card(seed, portrait)
        if (
            edited
        ):  # one line retyped, as gen_forgeries edits a card: still easy to read
            fields = generate_fields(random.Random(seed), AS_OF)
            card = field_edit(card, fields.__dict__, random.Random(f"demo-{sid}"))
        card.save(d / "front.jpg", quality=92)
        _back(seed).save(d / "back.jpg", quality=92)
        _face_frames(face, d / "face")
        print(d)  # noqa: T201


if __name__ == "__main__":
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--out", type=Path, required=True)
    p.add_argument(
        "--lfw", type=Path, default=LFW, help="the LFW folder (one folder per person)"
    )
    a = p.parse_args()
    build(a.out, a.lfw)
