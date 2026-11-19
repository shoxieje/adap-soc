"""Synthetic CCCD generator (M1): our own card layout, never a copy of the official design.

Every card carries a visible "MẪU / SPECIMEN – SYNTHETIC" watermark. The ID number follows the
structure check #3 validates (architecture §4.1), so a generated card passes the rules check on
its `--as-of` day; the fields saved next to the image are the ground truth for OCR. Names are
drawn from short lists of common Vietnamese name parts and belong to no one. Portraits come from LFW in data/raw/lfw/ (git-ignored).

Run from backend/:

    uv run python ../data/gen_cccd.py --out ../data/generated/cards/card-0001.jpg --seed 1 \\
        --as-of 2026-11-18 [--portrait ../data/raw/lfw/<name>/<name>_0001.jpg]
"""

import argparse
import json
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from ekyc.checks.document.rules import PROVINCE_CODES

WATERMARK = "MẪU / SPECIMEN – SYNTHETIC"
SIZE = (856, 540)  # ID-1 aspect ratio
SURNAMES = ["Nguyễn", "Trần", "Lê", "Phạm", "Hoàng", "Phan", "Vũ", "Võ", "Đặng", "Bùi"]
MIDDLE = {"Nam": ["Văn", "Đức", "Hữu", "Quang", "Minh"], "Nữ": ["Thị", "Thu", "Ngọc", "Mai"]}
GIVEN = ["An", "Bình", "Cường", "Dũng", "Huy", "Hải", "Linh", "Nam", "Phúc", "Tâm", "Vinh"]
# Fonts with Vietnamese glyphs, per OS. --font overrides.
FONTS = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


@dataclass(frozen=True)
class CardFields:
    """Ground truth for one card. Keys match the OCR fields check #3 reads."""

    id_number: str
    full_name: str
    dob: str  # DD/MM/YYYY
    sex: str  # Nam / Nữ
    place_of_origin: str
    expiry_date: str  # DD/MM/YYYY, or "Không thời hạn" from age 60


def _years_after(d: date, years: int) -> date:
    """The same day `years` later; 29/02 falls on 28/02 in a common year."""
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        return d.replace(year=d.year + years, day=28)


def _expiry(dob: date, as_of: date) -> str:
    """Valid until the next renewal age (25, 40, 60); from 60 the card does not expire."""
    for milestone in (25, 40, 60):
        if _years_after(dob, milestone) > as_of:
            return _years_after(dob, milestone).strftime("%d/%m/%Y")
    return "Không thời hạn"


def generate_fields(rng: random.Random, as_of: date) -> CardFields:
    sex = rng.choice(["Nam", "Nữ"])
    # adults only: 18 to 75 years old on `as_of`
    dob = as_of - timedelta(days=rng.randint(18 * 365 + 5, 75 * 365))
    century = (0 if dob.year < 2000 else 2) + (0 if sex == "Nam" else 1)
    province = rng.choice(sorted(PROVINCE_CODES))
    serial = f"{rng.randint(0, 999_999):06d}"
    name = f"{rng.choice(SURNAMES)} {rng.choice(MIDDLE[sex])} {rng.choice(GIVEN)}"
    return CardFields(
        id_number=f"{province}{century}{dob.year % 100:02d}{serial}",
        full_name=name.upper(),
        dob=dob.strftime("%d/%m/%Y"),
        sex=sex,
        place_of_origin=f"Mã tỉnh {province}",
        expiry_date=_expiry(dob, as_of),
    )


def _font(path: Path | None, size: int) -> ImageFont.FreeTypeFont:
    candidates = [path] if path else [Path(p) for p in FONTS]
    for p in candidates:
        if p is not None and p.is_file():
            return ImageFont.truetype(str(p), size=size)
    raise FileNotFoundError(f"no font with Vietnamese glyphs found; pass --font (tried {candidates})")


def render(fields: CardFields, portrait: Path | None, font: Path | None) -> Image.Image:
    w, h = SIZE
    card = Image.new("RGB", SIZE, (236, 242, 236))
    draw = ImageDraw.Draw(card)
    draw.rectangle([(0, 0), (w, 64)], fill=(40, 70, 60))
    draw.text((24, 32), "THẺ MẪU THỬ NGHIỆM eKYC", fill="white", font=_font(font, 26), anchor="lm")

    box = (32, 96, 232, 346)
    if portrait:
        card.paste(Image.open(portrait).convert("RGB").resize((box[2] - box[0], box[3] - box[1])), box[:2])
    else:
        draw.rectangle(box, fill=(200, 210, 200))
    draw.rectangle(box, outline=(40, 70, 60), width=2)

    label, value = _font(font, 15), _font(font, 22)
    rows = [
        ("Số định danh / ID No.", fields.id_number),
        ("Họ và tên / Name", fields.full_name),
        ("Ngày sinh / DOB", fields.dob),
        ("Giới tính / Sex", fields.sex),
        ("Nơi đăng ký khai sinh / Origin", fields.place_of_origin),
        ("Có giá trị đến / Expiry", fields.expiry_date),
    ]
    for i, (lbl, val) in enumerate(rows):
        y = 92 + i * 62
        draw.text((260, y), lbl, fill=(80, 90, 80), font=label)
        draw.text((260, y + 20), val, fill=(10, 20, 10), font=value)

    mark = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    ImageDraw.Draw(mark).text((w // 2, h // 2), WATERMARK, fill=(220, 30, 30, 150), font=_font(font, 44), anchor="mm")
    return Image.alpha_composite(card.convert("RGBA"), mark.rotate(18, center=(w // 2, h // 2))).convert("RGB")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, required=True, help="card image path; the fields go next to it as .json")
    p.add_argument("--seed", type=int, required=True)
    p.add_argument("--portrait", type=Path)
    p.add_argument("--font", type=Path)
    p.add_argument("--as-of", type=date.fromisoformat, required=True, help="the day the card is valid on (YYYY-MM-DD)")
    a = p.parse_args()
    fields = generate_fields(random.Random(a.seed), a.as_of)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    render(fields, a.portrait, a.font).save(a.out, quality=95)
    a.out.with_suffix(".json").write_text(json.dumps(asdict(fields), ensure_ascii=False, indent=2) + "\n")
    print(a.out)


if __name__ == "__main__":
    main()
