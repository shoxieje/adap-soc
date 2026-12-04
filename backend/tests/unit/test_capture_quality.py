"""Basic capture validity must not impose the supported ID-card layout."""

import io
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ekyc.capture.card import ingest_card
from ekyc.checks.document.capture_quality import CaptureQuality
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.store import ImageStore


def test_basic_capture_rejects_unusable_pixels_but_accepts_clear_wide_documents(
    tmp_path: Path,
) -> None:
    store = ImageStore(tmp_path, "synthetic-capture-quality-test")
    cfg = CheckThreshold(direction="higher_is_safer", threshold=0.5)
    clear = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(clear)
    for row in range(8):
        for column in range(16):
            draw.rectangle(
                (40 + column * 65, 40 + row * 65, 75 + column * 65, 60 + row * 65),
                fill=(25, 25, 25),
            )
    noise = Image.fromarray(
        np.random.default_rng(3).integers(0, 256, (600, 1200, 3), dtype=np.uint8)
    )
    captioned_blank = Image.new("RGB", (1200, 800), "white")
    ImageDraw.Draw(captioned_blank).text(
        (100, 755),
        "SPECIMEN SYNTHETIC",
        font=ImageFont.load_default(size=36),
        fill="black",
    )
    for image, expected in [
        (clear, "pass"),
        (clear.filter(ImageFilter.GaussianBlur(12)), "fail"),
        (Image.new("RGB", (1200, 600), "white"), "fail"),
        (noise, "fail"),
        (captioned_blank, "fail"),
    ]:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        card = ingest_card(store, buffer.getvalue(), "front")
        result = CaptureQuality(store=lambda: store).run(
            CheckInput(
                subject_id=card.capture_id,
                as_of=date(2026, 12, 4),
                refs={"card_front": card.capture_id},
            ),
            cfg,
        )
        assert result.status == expected, result.evidence


def test_generic_capture_does_not_mistake_sharp_document_borders_for_readable_print(
    tmp_path: Path,
) -> None:
    store = ImageStore(tmp_path, "synthetic-faded-document-test")
    card = Image.new("RGB", (856, 540), (236, 242, 236))
    draw = ImageDraw.Draw(card)
    for row in range(6):
        for column in range(16):
            draw.rectangle(
                (40 + column * 45, 70 + row * 65, 62 + column * 45, 85 + row * 65),
                fill=(15, 20, 15),
            )
    faded = Image.blend(card, Image.new("RGB", card.size, "white"), 0.9)
    frame = Image.new("RGB", (1280, 960), (50, 70, 90))
    frame.paste(faded, (212, 210))
    buffer = io.BytesIO()
    frame.save(buffer, format="PNG")
    capture = ingest_card(store, buffer.getvalue(), "front")
    result = CaptureQuality(store=lambda: store).run(
        CheckInput(
            subject_id=capture.capture_id,
            as_of=date(2026, 12, 4),
            refs={"card_front": capture.capture_id},
        ),
        CheckThreshold(direction="higher_is_safer", threshold=0.5),
    )
    assert result.status == "fail"


def test_complete_document_ignores_background_glyphs_at_frame_edges(
    tmp_path: Path,
) -> None:
    store = ImageStore(tmp_path, "synthetic-background-edge-test")
    card = Image.new("RGB", (856, 540), (236, 242, 236))
    draw = ImageDraw.Draw(card)
    for row in range(6):
        for column in range(16):
            draw.rectangle(
                (40 + column * 45, 70 + row * 65, 62 + column * 45, 85 + row * 65),
                fill=(15, 20, 15),
            )
    frame = Image.new("RGB", (1280, 960), (160, 170, 180))
    frame.paste(card, (212, 210))
    draw = ImageDraw.Draw(frame)
    draw.rectangle((0, 50, 8, 72), fill=(20, 20, 20))
    draw.rectangle((0, 100, 8, 122), fill=(20, 20, 20))
    buffer = io.BytesIO()
    frame.save(buffer, format="PNG")
    capture = ingest_card(store, buffer.getvalue(), "front")
    result = CaptureQuality(store=lambda: store).run(
        CheckInput(
            subject_id=capture.capture_id,
            as_of=date(2026, 12, 4),
            refs={"card_front": capture.capture_id},
        ),
        CheckThreshold(direction="higher_is_safer", threshold=0.5),
    )
    assert result.status == "pass", result.evidence


def test_basic_quality_intercepts_text_obscuring_glare_before_classifier(
    tmp_path: Path,
) -> None:
    store = ImageStore(tmp_path, "synthetic-glare-before-type")
    card = Image.new("RGB", (856, 540), (236, 242, 236))
    draw = ImageDraw.Draw(card)
    for row in range(6):
        for column in range(16):
            draw.rectangle(
                (40 + column * 45, 70 + row * 65, 62 + column * 45, 85 + row * 65),
                fill=(15, 20, 15),
            )
    draw.rectangle((240, 140, 650, 340), fill="white")
    buffer = io.BytesIO()
    card.save(buffer, format="PNG")
    capture = ingest_card(store, buffer.getvalue(), "front")
    result = CaptureQuality(store=lambda: store).run(
        CheckInput(
            subject_id=capture.capture_id,
            as_of=date(2026, 12, 4),
            refs={"card_front": capture.capture_id},
        ),
        CheckThreshold(direction="higher_is_safer", threshold=0.5),
    )
    assert result.status == "fail" and "GLARE_DETECTED" in result.reasons


def test_small_inner_rectangle_does_not_hide_clipped_document_text(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from ekyc.checks.document import capture_quality

    # Perception may return a spurious small rectangle inside a partial document.
    monkeypatch.setattr(
        capture_quality,
        "detect_card",
        lambda image: SimpleNamespace(
            quad=((400, 200), (650, 200), (650, 360), (400, 360)),
            area_ratio=0.055,
            clipped=False,
        ),
    )
    store = ImageStore(tmp_path, "synthetic-inner-rectangle-framing")
    frame = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(frame)
    draw.rectangle(
        (400, 200, 650, 360), fill=(236, 242, 236), outline=(40, 70, 60), width=2
    )
    draw.rectangle((400, 200, 650, 225), fill=(40, 70, 60))
    for y in range(240, 340, 20):
        for x in range(420, 630, 25):
            draw.rectangle((x, y, x + 12, y + 8), fill=(15, 20, 15))
    for y in [50, 90, 130, 170]:
        draw.rectangle((0, y, 8, y + 15), fill=(20, 20, 20))
    buffer = io.BytesIO()
    frame.save(buffer, format="PNG")
    card = ingest_card(store, buffer.getvalue(), "front")
    result = CaptureQuality(store=lambda: store).run(
        CheckInput(
            subject_id=card.capture_id,
            as_of=date(2026, 12, 4),
            refs={"card_front": card.capture_id},
        ),
        CheckThreshold(direction="higher_is_safer", threshold=0.5),
    )
    assert result.status == "fail" and "CARD_CROPPED" in result.reasons, result.evidence
