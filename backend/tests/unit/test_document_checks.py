"""Deterministic unit tests for document checks #1 (QualityGate), #2 (OCRCheck), #4 (Forgery).

All tests run without downloaded model weights (using fake engines/sessions and a
temporary encrypted `ImageStore`). No real citizen data is used anywhere.
"""

import io
import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.forgery import FRG_MODEL, Forgery
from ekyc.checks.document.ocr import (
    OCR_DET_MODEL,
    OCR_REC_MODEL,
    VIETOCR_VOCAB,
    OCRCheck,
    OnnxOCREngine,
    RuleBasedRegexExtractor,
    TextLine,
    card_field_sink_scope,
    decode_ctc_greedy,
)
from ekyc.checks.document.quality import QualityGate
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref
from ekyc.timing import Timer

AS_OF = date(2026, 11, 24)
Q_CFG = CheckThreshold(direction="higher_is_safer", threshold=0.5)
Q_UNTUNED = CheckThreshold(direction="higher_is_safer", threshold=None)
OCR_CFG = CheckThreshold(
    direction="higher_is_safer", threshold=0.75, grey_zone=(0.60, 0.75)
)
OCR_UNTUNED = CheckThreshold(direction="higher_is_safer", threshold=None)
FRG_CFG = CheckThreshold(
    direction="higher_is_riskier", threshold=0.2892, hard_threshold=0.9988
)
FRG_UNTUNED = CheckThreshold(direction="higher_is_riskier", threshold=None)


def _synthetic_card(
    bg: tuple[int, int, int] = (236, 242, 236), size: tuple[int, int] = (856, 540)
) -> Image.Image:
    """Render a crisp synthetic card-like image (no external font required)."""
    w, h = size
    img = Image.new("RGB", size, bg)
    draw = ImageDraw.Draw(img)
    # Header bar + portrait box + crisp horizontal text-like bars
    draw.rectangle([(0, 0), (w, int(h * 0.12))], fill=(40, 70, 60))
    draw.rectangle(
        [(int(w * 0.04), int(h * 0.18)), (int(w * 0.27), int(h * 0.65))],
        fill=(180, 195, 185),
        outline=(40, 70, 60),
        width=3,
    )
    for row in range(6):
        y = int(h * (0.18 + row * 0.115))
        draw.rectangle([(int(w * 0.31), y), (int(w * 0.56), y + 8)], fill=(90, 100, 90))
        for seg in range(5):
            x0 = int(w * (0.31 + seg * 0.11))
            draw.rectangle([(x0, y + 16), (x0 + 68, y + 32)], fill=(15, 25, 15))
    return img


def _paste_on_textured_bg(
    card_img: Image.Image, frame_size: tuple[int, int] = (1280, 960)
) -> Image.Image:
    rng = np.random.default_rng(42)
    base = np.full((frame_size[1], frame_size[0], 3), (90, 78, 68), dtype=np.float32)
    noise = rng.normal(0, 14, (frame_size[1] // 4, frame_size[0] // 4, 3)).astype(
        np.float32
    )
    bg = Image.fromarray(
        np.clip(base + np.repeat(np.repeat(noise, 4, 0), 4, 1), 0, 255).astype(np.uint8)
    )
    cw, ch = 856, 540
    bg.paste(
        card_img.resize((cw, ch), Image.Resampling.BICUBIC),
        ((frame_size[0] - cw) // 2, (frame_size[1] - ch) // 2),
    )
    return bg


def _store_card(store: ImageStore, img: Image.Image, side: str = "front") -> str:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG")
    ref = new_ref("img")
    store.put(ref, buf.getvalue())
    cap = CardCapture(
        capture_id=new_capture_id(),
        side=side,  # type: ignore[arg-type]
        image=ref,
        mime="image/png",
        width=img.width,
        height=img.height,
        captured_at="2026-11-24T00:00:00Z",  # type: ignore[arg-type]
    )
    save_capture(store, cap)
    return cap.capture_id


@pytest.fixture
def store(tmp_path: Path) -> ImageStore:
    return ImageStore(tmp_path / "store", "test-doc-key")


# ---- Check #1: QualityGate -----------------------------------------------------------------


def test_quality_gate_passes_clean_and_white_background_cards(
    store: ImageStore,
) -> None:
    qg = QualityGate(store=lambda: store)
    clean_id = _store_card(store, _synthetic_card((236, 242, 236)))
    white_id = _store_card(store, _synthetic_card((255, 255, 255)))

    res_clean = qg.run(
        CheckInput(subject_id="c-1", as_of=AS_OF, refs={"card_front": clean_id}), Q_CFG
    )
    res_white = qg.run(
        CheckInput(subject_id="c-2", as_of=AS_OF, refs={"card_front": white_id}), Q_CFG
    )

    assert res_clean.status == "pass" and res_clean.reasons == []
    assert res_white.status == "pass" and res_white.reasons == []
    assert res_white.evidence["front_metrics"]["glare_ratio"] == 0.0


def test_quality_gate_preserves_readable_matte_lighting_and_blank_highlights(
    store: ImageStore,
) -> None:
    base = _synthetic_card()
    pixels = np.asarray(base, dtype=np.float32)
    gain = 1 + 0.18 * (np.arange(base.width) / base.width - 0.5)
    diffuse = Image.fromarray(
        np.clip(pixels * gain[None, :, None], 0, 255).astype(np.uint8)
    )
    blank_highlight = base.copy()
    ImageDraw.Draw(blank_highlight).rectangle((740, 340, 815, 480), fill="white")
    for image in (diffuse, blank_highlight):
        result = QualityGate(store=lambda: store).run(
            CheckInput(
                subject_id="matte",
                as_of=AS_OF,
                refs={"card_front": _store_card(store, image)},
            ),
            Q_CFG,
        )
        assert result.status == "pass", result.reasons


def test_quality_gate_is_scale_invariant_on_high_res_cards(store: ImageStore) -> None:
    qg = QualityGate(store=lambda: store)
    high_res = _synthetic_card().resize((2568, 1620), Image.Resampling.BICUBIC)
    cid = _store_card(store, high_res)
    res = qg.run(
        CheckInput(subject_id="c-hr", as_of=AS_OF, refs={"card_front": cid}), Q_CFG
    )
    assert res.status == "pass" and res.reasons == []


def test_quality_gate_rejects_blur_glare_crop_and_non_cards(store: ImageStore) -> None:
    qg = QualityGate(store=lambda: store)
    base = _synthetic_card()

    # Blur
    blurred = base.filter(ImageFilter.GaussianBlur(3.5))
    r_blur = qg.run(
        CheckInput(
            subject_id="c-blur",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, blurred)},
        ),
        Q_CFG,
    )
    assert r_blur.status == "fail" and "CARD_BLURRED" in r_blur.reasons

    # Localized V=255 glare patch (8% area) -> emits GLARE_DETECTED (policy R1b lighting hint)
    glared = base.copy()
    side = int(np.sqrt(0.08 * glared.width * glared.height))
    ImageDraw.Draw(glared).rectangle(
        [(300, 140), (300 + side, 140 + side)], fill=(255, 255, 255)
    )
    r_glare = qg.run(
        CheckInput(
            subject_id="c-glare",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, glared)},
        ),
        Q_CFG,
    )
    assert r_glare.status == "fail" and "GLARE_DETECTED" in r_glare.reasons
    assert any(
        code.upper() in {"GLARE", "GLARE_DETECTED"} or code.upper().startswith("GLARE_")
        for code in r_glare.reasons
    )

    # 25% area crop (428x270)
    cropped = base.crop((0, 0, 428, 270))
    r_crop = qg.run(
        CheckInput(
            subject_id="c-crop",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, cropped)},
        ),
        Q_CFG,
    )
    assert r_crop.status == "fail" and "CARD_CROPPED" in r_crop.reasons

    # Random noise (no card)
    noise = Image.fromarray(
        np.random.default_rng(1).integers(0, 256, (540, 856, 3), dtype=np.uint8)
    )
    r_noise = qg.run(
        CheckInput(
            subject_id="c-noise",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, noise)},
        ),
        Q_CFG,
    )
    assert r_noise.status == "fail" and r_noise.reasons == ["CARD_NOT_FOUND"]

    # Blank solid frame
    blank = Image.new("RGB", (856, 540), (255, 255, 255))
    r_blank = qg.run(
        CheckInput(
            subject_id="c-blank",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, blank)},
        ),
        Q_CFG,
    )
    assert r_blank.status == "fail" and r_blank.reasons == ["CARD_NOT_FOUND"]


def test_quality_gate_detects_quad_in_uncropped_frame_and_handles_failures(
    store: ImageStore,
) -> None:
    qg = QualityGate(store=lambda: store)
    uncropped = _paste_on_textured_bg(_synthetic_card())
    det = detect_card(uncropped)
    assert det.quad is not None and det.is_card_like

    res = qg.run(
        CheckInput(
            subject_id="c-unc",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, uncropped)},
        ),
        Q_CFG,
    )
    assert res.status == "pass"
    assert res.evidence["front_metrics"]["quad_detected"] is True

    # Missing input & untuned
    r_miss = qg.run(CheckInput(subject_id="c-miss", as_of=AS_OF), Q_CFG)
    assert r_miss.status == "error" and r_miss.reasons == ["MISSING_INPUT"]

    r_unt = qg.run(
        CheckInput(
            subject_id="c-unt",
            as_of=AS_OF,
            refs={"card_front": _store_card(store, _synthetic_card())},
        ),
        Q_UNTUNED,
    )
    assert r_unt.status == "error" and r_unt.reasons == ["THRESHOLD_NOT_SET"]


# ---- Check #2: OCRCheck --------------------------------------------------------------------


def test_decode_ctc_greedy_decodes_vietnamese_diacritics() -> None:
    target = "Nữ 079"
    # Build T x (len(VIETOCR_VOCAB) + 1) logits with repeats and blanks
    indices = [0]
    for ch in target:
        idx = VIETOCR_VOCAB.index(ch) + 1
        indices.extend([idx, idx, 0])
    logits = np.full((len(indices), len(VIETOCR_VOCAB) + 1), -8.0, dtype=np.float32)
    for t_step, cls_idx in enumerate(indices):
        logits[t_step, cls_idx] = 8.0
    text, conf = decode_ctc_greedy(logits)
    assert text == target
    assert conf > 0.99


def test_regex_extractor_handles_viet_nam_header_name_and_date_order() -> None:
    raw1 = (
        "CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM\n"
        "Số định danh / ID No.\n079304000123\n"
        "Họ và tên / Name\nNGUYỄN VĂN MẪU\n"
        "Ngày sinh / DOB\n15/06/2004\n"
        "Giới tính / Sex: Nữ\n"
        "Có giá trị đến / Expiry\n15/06/2029"
    )
    f1 = RuleBasedRegexExtractor.parse_raw_text(raw1)
    assert f1 == {
        "id_number": "079304000123",
        "full_name": "NGUYỄN VĂN MẪU",
        "dob": "15/06/2004",
        "sex": "Nữ",
        "expiry_date": "15/06/2029",
    }

    # Issue date before DOB + "Không thời hạn" + person named "NAM" who is female
    raw2 = (
        "Số định danh: 001155000123\n"
        "Họ và tên / Name\nĐẶNG THỊ NAM\n"
        "Ngày cấp: 10/05/2021\n"
        "Ngày sinh: 15/03/1955\n"
        "Giới tính: Nữ\n"
        "Có giá trị đến: Không thời hạn"
    )
    f2 = RuleBasedRegexExtractor.parse_raw_text(raw2)
    assert f2["dob"] == "15/03/1955"
    assert f2["expiry_date"] == "Không thời hạn"
    assert f2["issue_date"] == "10/05/2021"
    assert f2["sex"] == "Nữ"
    assert f2["full_name"] == "ĐẶNG THỊ NAM"


class FakeOCREngine:
    version = "fake-ocr/v1"

    def __init__(self, responses: list[list[TextLine]]) -> None:
        self._iter = iter(responses)

    def extract_lines(self, img: Image.Image, t: Timer) -> list[TextLine]:
        _ = (img, t)
        return next(self._iter)


def test_ocr_check_masks_pii_wires_sink_supports_both_sides_and_ignores_inp_fields(
    store: ImageStore,
) -> None:
    front_lines = [
        TextLine("Số định danh / ID No.", 0.96),
        TextLine("079304000123", 0.99),
        TextLine("Họ và tên / Name", 0.95),
        TextLine("NGUYỄN VĂN MẪU", 0.98),
        TextLine("Ngày sinh / DOB", 0.95),
        TextLine("15/06/2004", 0.99),
        TextLine("Giới tính / Sex", 0.92),
        TextLine("Nữ", 0.97),
    ]
    back_lines = [
        TextLine("Có giá trị đến / Expiry", 0.95),
        TextLine("15/06/2029", 0.99),
        TextLine("Ngày cấp: 10/05/2021", 0.94),
    ]
    saved: dict[str, Any] = {}

    class Sink:
        def save(
            self,
            *,
            case_id: str,
            capture_id: str,
            fields: Mapping[str, str],
            confidences: Mapping[str, float],
        ) -> None:
            saved["case_id"] = case_id
            saved["capture_id"] = capture_id
            saved["fields"] = dict(fields)
            saved["confidences"] = dict(confidences)

    front_id = _store_card(store, _synthetic_card(), side="front")
    back_id = _store_card(store, _synthetic_card(), side="back")
    check = OCRCheck(
        engine=FakeOCREngine([front_lines, back_lines]), store=lambda: store
    )
    assert check.model_version == "fake-ocr/v1"

    with card_field_sink_scope(Sink()):
        res = check.run(
            CheckInput(
                subject_id="case-ocr-1",
                as_of=AS_OF,
                refs={"card_front": front_id, "card_back": back_id},
                # Must NOT short-circuit OCR extraction
                fields={"id_number": "999999999999"},
            ),
            OCR_CFG,
        )

    assert res.status == "pass" and res.reasons == []
    assert res.evidence["id_masked"] == "***123"
    assert res.evidence["sides_scanned"] == ["front", "back"]
    # Zero plaintext PII in CheckResult.evidence
    assert "fields" not in res.evidence
    ev_blob = json.dumps(res.evidence, ensure_ascii=False)
    for secret in ("079304000123", "NGUYỄN VĂN MẪU", "15/06/2004", "15/06/2029"):
        assert secret not in ev_blob

    # Sink received all encrypted-bound fields from both sides
    assert saved["capture_id"] == front_id
    assert saved["fields"]["id_number"] == "079304000123"
    assert saved["fields"]["full_name"] == "NGUYỄN VĂN MẪU"
    assert saved["fields"]["expiry_date"] == "15/06/2029"
    assert saved["fields"]["issue_date"] == "10/05/2021"


def test_ocr_check_grey_zone_missing_fields_and_pinned_failures(
    store: ImageStore, tmp_path: Path
) -> None:
    cid = _store_card(store, _synthetic_card())

    # Grey zone (triggers R1b retake in policy)
    low_conf_lines = [
        TextLine("Số định danh: 079304000123", 0.68),
        TextLine("Họ và tên: NGUYỄN VĂN MẪU", 0.68),
        TextLine("Ngày sinh: 15/06/2004", 0.68),
        TextLine("Giới tính: Nữ", 0.68),
        TextLine("Có giá trị đến: 15/06/2029", 0.68),
    ]
    res_grey = OCRCheck(
        engine=FakeOCREngine([low_conf_lines]), store=lambda: store
    ).run(CheckInput(subject_id="c-g", as_of=AS_OF, refs={"card_front": cid}), OCR_CFG)
    assert res_grey.status == "grey" and "OCR_UNCERTAIN" in res_grey.reasons

    # Empty lines -> UNREADABLE_FIELD
    res_empty = OCRCheck(engine=FakeOCREngine([[]]), store=lambda: store).run(
        CheckInput(subject_id="c-e", as_of=AS_OF, refs={"card_front": cid}), OCR_CFG
    )
    assert res_empty.status == "error" and res_empty.reasons == ["UNREADABLE_FIELD"]

    # Missing model weights -> MODEL_MISSING (never a pass)
    missing_det = PinnedModel(
        "ocr-1", "r", "det.onnx", "0" * 64, onnx_session, root=tmp_path
    )
    missing_rec = PinnedModel(
        "ocr-1", "r", "rec.onnx", "0" * 64, onnx_session, root=tmp_path
    )
    res_missing = OCRCheck(
        engine=OnnxOCREngine(missing_det, missing_rec),
        store=lambda: store,
    ).run(CheckInput(subject_id="c-m", as_of=AS_OF, refs={"card_front": cid}), OCR_CFG)
    assert res_missing.status == "error" and res_missing.reasons == ["MODEL_MISSING"]

    # Default model_version uses pinned registry version (D-038)
    assert (
        OCRCheck().model_version == OCR_REC_MODEL.version == "ocr-1/ppocrv3-viesvtr-v7"
    )
    assert OCR_DET_MODEL.version == OCR_REC_MODEL.version


# ---- Check #4: Forgery ---------------------------------------------------------------------


class _FakeInput:
    name = "card"


class _FakeSession:
    def __init__(self, probs_seq: list[list[float]]) -> None:
        self._iter = iter(probs_seq)
        self.seen_shapes: list[tuple[int, ...]] = []

    def get_inputs(self) -> list[_FakeInput]:
        return [_FakeInput()]

    def run(self, _out: Any, feed: dict[str, np.ndarray]) -> list[np.ndarray]:
        arr = feed["card"]
        self.seen_shapes.append(tuple(arr.shape))
        return [np.array([next(self._iter)], dtype=np.float32)]


def _pinned_fake(
    tmp_path: Path, probs_seq: list[list[float]]
) -> tuple[PinnedModel[Any], _FakeSession]:
    weights = tmp_path / "FRG-1" / "r03" / "model.onnx"
    weights.parent.mkdir(parents=True, exist_ok=True)
    weights.write_bytes(b"fake-onnx")
    from ekyc.io import file_sha256

    sess = _FakeSession(probs_seq)
    model = PinnedModel(
        "FRG-1",
        "r03",
        "model.onnx",
        file_sha256(weights),
        lambda _p: sess,
        root=tmp_path,
    )
    return model, sess


def test_forgery_scoring_dual_side_and_strict_cfg_reasons(
    store: ImageStore, tmp_path: Path
) -> None:
    front_id = _store_card(store, _synthetic_card(), side="front")
    back_id = _store_card(store, _synthetic_card(), side="back")

    # Pass: low risk, zero leaked reasons
    m_pass, sess_pass = _pinned_fake(tmp_path, [[0.92, 0.05, 0.03], [0.88, 0.06, 0.06]])
    r_pass = Forgery(model=m_pass, store=lambda: store).run(
        CheckInput(
            subject_id="f-pass",
            as_of=AS_OF,
            refs={"card_front": front_id, "card_back": back_id},
        ),
        FRG_CFG,
    )
    assert r_pass.status == "pass" and r_pass.reasons == []
    assert r_pass.score == pytest.approx(0.12, abs=1e-4)
    assert sess_pass.seen_shapes == [(1, 3, 480, 768), (1, 3, 480, 768)]

    # Dual-side max: genuine front + recapture back -> hard_fail (RED)
    m_red, _ = _pinned_fake(tmp_path, [[0.95, 0.03, 0.02], [0.0005, 0.9990, 0.0005]])
    r_red = Forgery(model=m_red, store=lambda: store).run(
        CheckInput(
            subject_id="f-red",
            as_of=AS_OF,
            refs={"card_front": front_id, "card_back": back_id},
        ),
        FRG_CFG,
    )
    assert r_red.status == "hard_fail"
    assert "FORGED_DOCUMENT" in r_red.reasons
    assert "RECAPTURE_SUSPECTED" in r_red.reasons

    # Untuned cfg -> THRESHOLD_NOT_SET only (no leaked FORGED_DOCUMENT / RECAPTURE_SUSPECTED)
    m_unt, _ = _pinned_fake(tmp_path, [[0.01, 0.98, 0.01]])
    r_unt = Forgery(model=m_unt, store=lambda: store).run(
        CheckInput(subject_id="f-unt", as_of=AS_OF, refs={"card_front": front_id}),
        FRG_UNTUNED,
    )
    assert r_unt.status == "error" and r_unt.reasons == ["THRESHOLD_NOT_SET"]
    assert r_unt.score == pytest.approx(0.99, abs=1e-4)


def test_forgery_pinned_model_failure_modes(store: ImageStore, tmp_path: Path) -> None:
    cid = _store_card(store, _synthetic_card())
    missing = PinnedModel(
        "FRG-1", "r03", "model.onnx", "0" * 64, onnx_session, root=tmp_path
    )
    r_miss = Forgery(model=missing, store=lambda: store).run(
        CheckInput(subject_id="f-m", as_of=AS_OF, refs={"card_front": cid}), FRG_CFG
    )
    assert r_miss.status == "error" and r_miss.reasons == ["MODEL_MISSING"]

    bad_file = tmp_path / "FRG-1" / "r03" / "model.onnx"
    bad_file.parent.mkdir(parents=True, exist_ok=True)
    bad_file.write_bytes(b"tampered")
    r_hash = Forgery(model=missing, store=lambda: store).run(
        CheckInput(subject_id="f-h", as_of=AS_OF, refs={"card_front": cid}), FRG_CFG
    )
    assert r_hash.status == "error" and r_hash.reasons == ["MODEL_HASH_MISMATCH"]
    assert Forgery().model_version == FRG_MODEL.version == "FRG-1/r03"


def test_quality_gate_glare_triggers_r1b_lighting_retake_hint(
    store: ImageStore,
) -> None:
    """Real #1 QualityGate GLARE_DETECTED -> policy R1b emits retake_hint='lighting'."""
    from ekyc.checks.document.rules import CCCDRules
    from ekyc.policy.engine import DocumentRequest, evaluate
    from ekyc.policy.thresholds import load_thresholds

    glared = _synthetic_card().copy()
    side = int(np.sqrt(0.08 * glared.width * glared.height))
    ImageDraw.Draw(glared).rectangle(
        [(300, 140), (300 + side, 140 + side)], fill=(255, 255, 255)
    )
    cid = _store_card(store, glared)
    q_res = QualityGate(store=lambda: store).run(
        CheckInput(subject_id="c-r1b", as_of=AS_OF, refs={"card_front": cid}), Q_CFG
    )
    ocr_res = OCRCheck(
        engine=FakeOCREngine(
            [
                [
                    TextLine("Số định danh: 079304000123", 0.68),
                    TextLine("Họ và tên: NGUYỄN VĂN MẪU", 0.68),
                    TextLine("Ngày sinh: 15/06/2004", 0.68),
                    TextLine("Giới tính: Nữ", 0.68),
                    TextLine("Có giá trị đến: 15/06/2029", 0.68),
                ]
            ]
        ),
        store=lambda: store,
    ).run(
        CheckInput(subject_id="c-r1b", as_of=AS_OF, refs={"card_front": cid}), OCR_CFG
    )
    cccd_res = CCCDRules().run(
        CheckInput(
            subject_id="c-r1b",
            as_of=AS_OF,
            fields={
                "id_number": "079304000123",
                "dob": "15/06/2004",
                "sex": "Nam",  # contradicts digit 3 -> hard_fail, rescued by R1b because OCR is grey
                "expiry_date": "15/06/2029",
            },
        ),
        CheckThreshold(direction="higher_is_safer", threshold=None),
    )

    decision = evaluate(
        "c-r1b", [q_res, ocr_res, cccd_res], load_thresholds(), card_retakes=0
    )
    assert isinstance(decision, DocumentRequest)
    assert decision.retake_hint == "lighting"


@pytest.mark.parametrize("angle", [0.0, 10.0, 25.0])
def test_card_detect_finds_the_card_corners_in_a_rotated_frame(angle: float) -> None:
    """A regression guard for the card_detect speed-up: the quad lands on the card's true
    corners (within 4% of its width) on a textured frame turned by `angle` degrees. Beyond
    about 25 degrees the oriented Hough stage no longer pairs the sides, before and after."""
    frame = _paste_on_textured_bg(_synthetic_card())
    w, h = frame.size
    cx, cy = w / 2, h / 2
    x0, y0 = (w - 856) / 2, (h - 540) / 2
    corners = np.array([(x0, y0), (x0 + 856, y0), (x0 + 856, y0 + 540), (x0, y0 + 540)])
    turned = frame.rotate(
        angle, resample=Image.Resampling.BICUBIC, fillcolor=(90, 78, 68)
    )
    t = np.deg2rad(angle)  # PIL turns counter-clockwise on screen: y points down
    rot = np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
    truth = (corners - (cx, cy)) @ rot.T + (cx, cy)

    det = detect_card(turned)

    assert det.quad is not None and det.is_card_like
    found = np.array(det.quad)
    nearest = np.linalg.norm(found[:, None, :] - truth[None, :, :], axis=2).min(axis=1)
    assert nearest.max() < 0.04 * 856, nearest
