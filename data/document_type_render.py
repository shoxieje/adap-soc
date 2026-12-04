"""Capture diversity for DOC-1; generated mock documents only, visibly watermarked."""

import io
import random
from pathlib import Path

import cv2
import numpy as np
from gen_cccd import SIZE, WATERMARK, _font
from PIL import Image, ImageDraw, ImageFilter

TRAIN_FAMILIES = ("loyalty", "library", "student", "bank", "receipt", "qr_card")
TEST_FAMILIES = ("boarding", "insurance", "access", "invoice")


def mark(image: Image.Image) -> Image.Image:
    image = image.copy()
    ImageDraw.Draw(image).text(
        (image.width // 2, image.height - 16),
        WATERMARK,
        font=_font(None, 21),
        anchor="ms",
        fill=(185, 25, 25),
        stroke_width=1,
        stroke_fill="white",
    )
    return image


def negative(
    seed: int, portrait: Path | None, family: str, font: Path | None
) -> Image.Image:
    rng = random.Random(seed)
    card = Image.new(
        "RGB", SIZE, rng.choice([(236, 242, 236), (235, 237, 245), (245, 239, 230)])
    )
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, 855, 64), fill=(40, 70, 60))
    title = {
        "loyalty": "THẺ KHÁCH HÀNG / LOYALTY",
        "library": "THẺ THƯ VIỆN / LIBRARY",
        "student": "THẺ SINH VIÊN / STUDENT",
        "bank": "THẺ THANH TOÁN / PAYMENT",
        "receipt": "BIÊN NHẬN / RECEIPT",
        "qr_card": "THẺ QR / ACCESS CODE",
        "boarding": "THẺ LÊN TÀU / BOARDING",
        "insurance": "THẺ BẢO HIỂM / INSURANCE",
        "access": "THẺ RA VÀO / VISITOR",
        "invoice": "HÓA ĐƠN / INVOICE",
    }[family]
    draw.text((24, 18), title, font=_font(font, 25), fill="white")
    if portrait:
        with Image.open(portrait) as opened:
            card.paste(opened.convert("RGB").resize((200, 250)), (32, 96))
    else:
        draw.rectangle((32, 96, 232, 346), fill=(200, 210, 200))
    for i in range(6):
        y = 92 + i * 62
        draw.text(
            (260, y),
            rng.choice(
                [
                    "Thành viên / Member",
                    "Hạng / Tier",
                    "Điểm / Points",
                    "Chi nhánh / Branch",
                ]
            ),
            font=_font(font, 15),
            fill=(80, 90, 80),
        )
        draw.text(
            (260, y + 20),
            f"DEMO {rng.randrange(100000):05d}",
            font=_font(font, 22),
            fill=(10, 20, 10),
        )
    if family in {"bank", "qr_card", "boarding", "invoice"}:
        for i in range(45):
            x = 300 + i * 9
            draw.rectangle((x, 405, x + rng.choice([2, 4, 6]), 465), fill=(15, 20, 15))
    overlay = Image.new("RGBA", SIZE, (0, 0, 0, 0))
    ImageDraw.Draw(overlay).text(
        (428, 270),
        WATERMARK,
        font=_font(None, 44),
        anchor="mm",
        fill=(220, 30, 30, 150),
    )
    return Image.alpha_composite(
        card.convert("RGBA"), overlay.rotate(18, center=(428, 270))
    ).convert("RGB")


def photograph(
    card: Image.Image, seed: int, profile: str, heldout: bool
) -> Image.Image:
    """Simulation, not an actual phone/device holdout. Test conditions stay in test."""
    rng = np.random.default_rng(seed)
    width, height = (1280, 960) if heldout else (1024, 768)
    yy, xx = np.mgrid[:height, :width]
    base = np.empty((height, width, 3), np.float32)
    colour = rng.uniform(35, 135, 3)
    for ch in range(3):
        texture = 9 * np.sin(xx / (11 if heldout else 35) + ch) + 7 * np.cos(
            yy / (23 if heldout else 61)
        )
        base[:, :, ch] = colour[ch] + texture + rng.normal(0, 2, (height, width))
    size = width * (0.72 if profile == "flat" else float(rng.uniform(0.64, 0.80)))
    short = size / (SIZE[0] / SIZE[1])
    cx, cy = width / 2, height / 2
    quad = np.float32(
        [
            [cx - size / 2, cy - short / 2],
            [cx + size / 2, cy - short / 2],
            [cx + size / 2, cy + short / 2],
            [cx - size / 2, cy + short / 2],
        ]
    )
    if profile != "flat":
        quad += rng.uniform(-size * 0.035, size * 0.035, (4, 2)).astype(np.float32)
    transform = cv2.getPerspectiveTransform(
        np.float32([[0, 0], [855, 0], [855, 539], [0, 539]]), quad
    )
    warped = cv2.warpPerspective(np.asarray(card), transform, (width, height))
    mask = (
        cv2.warpPerspective(np.ones((540, 856), np.uint8), transform, (width, height))
        > 0
    )
    base[mask] = warped[mask]
    illumination = 1 + (0.18 if heldout else 0.10) * (xx / width - 0.5)
    if profile == "low_light":
        illumination *= 0.72
    base *= illumination[:, :, None]
    image = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    if profile == "jpeg":
        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=55)
        image = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    elif profile == "blur":
        image = image.filter(ImageFilter.GaussianBlur(4.5))
    elif profile == "glare":
        ImageDraw.Draw(image).rectangle(
            (int(cx), int(cy - 100), int(cx + 210), int(cy + 110)), fill="white"
        )
    elif profile == "crop":
        image = image.crop(
            (
                int(cx - size / 2 + 80),
                int(cy - short / 2 + 30),
                int(cx + size / 2 - 80),
                int(cy + short / 2 - 30),
            )
        ).resize((width, height))
    return mark(image)
