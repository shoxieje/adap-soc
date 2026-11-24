"""Check #2: OCR for Vietnamese CCCD cards (architecture §4, Check #2).

Pipeline (ONNX Runtime, CPU, D-038 pinned models):
- Text-line detection: PaddleOCR PP-OCRv3 DBNet (`det.onnx`).
- Vietnamese text-line recognition: VieSVTR v7 (`viesvtr_v7.onnx`, single-pass CTC over
  the 229-character VietOCR vocabulary covering all Vietnamese diacritics).
- Field extraction: extracts required fields (`id_number`, `full_name`, `dob`, `sex`,
  `expiry_date`) and optional fields (`place_of_origin`, `issue_date`) across both
  `card_front` and `card_back` (D-043).

Privacy: raw OCR field values NEVER appear in `CheckResult.evidence` or logs (only the
last 3 digits of `id_number`, field names, and confidences). Extracted values are handed
to the active `CardFieldSink` (if scoped by the service) to be encrypted at rest in the
`cardfield` table (`ekyc.storage.fields.FieldCipher`).
"""

import math
import re
import unicodedata
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date
from typing import Any, Protocol

import cv2
import numpy as np
import onnxruntime as ort
from PIL import Image

from ekyc.checks.base import (
    CheckFailure,
    Score,
    ScoredCheck,
    check_result,
    status_from_score,
)
from ekyc.checks.document.card_detect import detect_card
from ekyc.checks.document.forgery_features import Quad
from ekyc.checks.document.rules import parse_date
from ekyc.checks.images import load_image
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.pinned import PinnedModel
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import load_card
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

REQUIRED_FIELDS = ("id_number", "full_name", "dob", "sex", "expiry_date")

# VietOCR 229-character vocabulary verbatim (index 0 = CTC blank, real chars start at 1).
VIETOCR_VOCAB = (
    "aAàÀảẢãÃáÁạẠăĂằẰẳẲẵẴắẮặẶâÂầẦẩẨẫẪấẤậẬbBcCdDđĐeEèÈẻẺẽẼéÉẹẸêÊềỀểỂễỄếẾệỆ"
    "fFgGhHiIìÌỉỈĩĨíÍịỊjJkKlLmMnNoOòÒỏỎõÕóÓọỌôÔồỒổỔỗỖốỐộỘơƠờỜởỞỡỠớỚợỢpPqQrR"
    "sStTuUùÙủỦũŨúÚụỤưƯừỪửỬữỮứỨựỰvVwWxXyYỳỲỷỶỹỸýÝỵỴzZ0123456789"
    "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~ "
)

# DBNet detection preprocessing (ImageNet stats, PaddleOCR PP-OCRv3)
_DET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_DET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
_DET_MAX_SIDE = 960
_DET_BIN_THRESH = 0.3
_DET_BOX_THRESH = 0.5
_DET_UNCLIP_RATIO = 1.65

# VieSVTR recognition input geometry (matches ngocthua830/viesvtr infer.py)
_REC_HEIGHT = 64
_REC_W_STRIDE = 4
_REC_W_MIN = 32
_REC_W_MAX = 1600

OCR_DET_MODEL: PinnedModel[ort.InferenceSession] = PinnedModel.from_registry(
    "ocr-1", onnx_session, filename="det.onnx"
)
OCR_REC_MODEL: PinnedModel[ort.InferenceSession] = PinnedModel.from_registry(
    "ocr-1", onnx_session, filename="viesvtr_v7.onnx"
)


@dataclass(frozen=True)
class TextLine:
    """One detected and recognized text line on a card."""

    text: str
    confidence: float
    box: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)  # x1, y1, x2, y2


class OCREngine(Protocol):
    """Protocol for OCR implementations (ONNX DBNet+VieSVTR or test fakes)."""

    @property
    def version(self) -> str: ...

    def extract_lines(self, img: Image.Image, t: Timer) -> list[TextLine]:
        """Return recognized text lines in top-to-bottom reading order."""
        ...


class CardFieldSink(Protocol):
    """Where OCR hands extracted fields to be encrypted in `cardfield` (never in evidence)."""

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None: ...


_field_sink: ContextVar[CardFieldSink | None] = ContextVar(
    "card_field_sink", default=None
)


@contextmanager
def card_field_sink_scope(sink: CardFieldSink | None) -> Iterator[None]:
    token = _field_sink.set(sink)
    try:
        yield
    finally:
        _field_sink.reset(token)


# ---- CTC decoding & image helpers ----------------------------------------------------------


def decode_ctc_greedy(logits: np.ndarray) -> tuple[str, float]:
    """Decode VieSVTR CTC logits `(T, V)` into `(text, mean_nonblank_confidence)`."""
    arr = np.asarray(logits, dtype=np.float32)
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2 or arr.shape[0] == 0:
        return "", 0.0
    shifted = arr - arr.max(axis=-1, keepdims=True)
    exp_x = np.exp(shifted)
    probs = exp_x / exp_x.sum(axis=-1, keepdims=True)
    ids = probs.argmax(axis=-1)
    confs = probs.max(axis=-1)

    chars: list[str] = []
    prev = -1
    for idx in ids.tolist():
        if idx != prev and idx != 0 and 1 <= idx <= len(VIETOCR_VOCAB):
            chars.append(VIETOCR_VOCAB[idx - 1])
        prev = idx

    keep = ids != 0
    mean_conf = float(confs[keep].mean()) if bool(np.any(keep)) else 0.0
    text = unicodedata.normalize("NFC", "".join(chars)).strip()
    return text, float(np.clip(mean_conf, 0.0, 1.0))


def _straighten_card(img: Image.Image, quad: Quad | None) -> Image.Image:
    rgb = img.convert("RGB")
    if quad is None:
        return rgb
    pts = np.asarray(quad, dtype=np.float64)
    w = int(
        round(
            max(
                float(np.linalg.norm(pts[1] - pts[0])),
                float(np.linalg.norm(pts[2] - pts[3])),
            )
        )
    )
    h = int(
        round(
            max(
                float(np.linalg.norm(pts[3] - pts[0])),
                float(np.linalg.norm(pts[2] - pts[1])),
            )
        )
    )
    w = max(w, 856)
    h = max(h, 540)
    (tlx, tly), (trx, try_), (brx, bry), (blx, bly) = quad
    return rgb.transform(
        (w, h),
        Image.Transform.QUAD,
        (tlx, tly, blx, bly, brx, bry, trx, try_),
        Image.Resampling.BICUBIC,
    )


def _suppress_red_overlay(rgb: np.ndarray) -> np.ndarray:
    """Chromatic red-channel dropout for red stamps/watermarks over dark printed text.

    Printed text is neutral dark ink (low R, G, B); red security stamps and synthetic
    watermarks have high R with much lower G and B. Replacing high-saturation bright-red
    overlay pixels with neutral R keeps dark text crisp while preventing overlapping red
    overlays from merging adjacent text contours.
    """
    r = rgb[:, :, 0].astype(np.int16)
    g = rgb[:, :, 1].astype(np.int16)
    b = rgb[:, :, 2].astype(np.int16)
    mask = (r - np.maximum(g, b) > 35) & (r > 130)
    if not np.any(mask):
        return rgb
    out = rgb.copy()
    out[mask, 1] = out[mask, 0]
    out[mask, 2] = out[mask, 0]
    return out


def _preprocess_det(rgb: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Resize RGB image to multiples of 32 and normalize for PP-OCRv3 DBNet."""
    h, w = rgb.shape[:2]
    scale = min(1.0, _DET_MAX_SIDE / float(max(h, w)))
    nh = max(32, int(round(h * scale / 32.0)) * 32)
    nw = max(32, int(round(w * scale / 32.0)) * 32)
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
    # PaddleOCR PP-OCRv3 DBNet expects BGR channel order
    bgr = resized[:, :, ::-1]
    x = (bgr.astype(np.float32) / 255.0 - _DET_MEAN) / _DET_STD
    blob = np.ascontiguousarray(x.transpose(2, 0, 1)[np.newaxis, ...])
    return blob, w / float(nw), h / float(nh)


def _postprocess_det(
    prob_map: np.ndarray, sx: float, sy: float, orig_w: int, orig_h: int
) -> list[tuple[int, int, int, int]]:
    """Extract expanded axis-aligned line crops `(x1, y1, x2, y2)` in reading order."""
    pmap = np.asarray(prob_map, dtype=np.float32)
    while pmap.ndim > 2:
        pmap = pmap[0]
    bitmap = (pmap > _DET_BIN_THRESH).astype(np.uint8)
    contours, _ = cv2.findContours(bitmap, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    max_line_h = max(60, int(round(0.18 * orig_h)))
    raw_boxes: list[tuple[int, int, int, int]] = []
    for cnt in contours:
        if len(cnt) < 3:
            continue
        x, y, bw, bh = cv2.boundingRect(cnt)
        if bw < 4 or bh < 4:
            continue
        # Score = mean probability inside the contour mask
        roi_mask = np.zeros((bh, bw), dtype=np.uint8)
        shifted = cnt - np.array([[[x, y]]])
        cv2.fillPoly(roi_mask, [shifted], 1)
        roi_prob = pmap[y : y + bh, x : x + bw]
        score = float(cv2.mean(roi_prob, mask=roi_mask)[0])
        if score < _DET_BOX_THRESH:
            continue

        # DBNet unclip expansion: expand slightly more vertically to keep Vietnamese diacritics
        area = float(cv2.contourArea(cnt))
        peri = float(cv2.arcLength(cnt, True))
        if peri < 1.0:
            continue
        dist = area * _DET_UNCLIP_RATIO / peri
        pad_x = max(2.0, dist * 0.9)
        pad_y = max(3.0, dist * 1.15)
        x1 = max(0, int(math.floor((x - pad_x) * sx)))
        y1 = max(0, int(math.floor((y - pad_y) * sy)))
        x2 = min(orig_w, int(math.ceil((x + bw + pad_x) * sx)))
        y2 = min(orig_h, int(math.ceil((y + bh + pad_y) * sy)))
        # Drop giant non-line regions (e.g. rotated diagonal watermarks)
        if x2 - x1 >= 8 and 8 <= (y2 - y1) <= max_line_h:
            raw_boxes.append((x1, y1, x2, y2))

    if not raw_boxes:
        return []

    # Sort top-to-bottom; group boxes on the same visual row and sort left-to-right
    heights = [b[3] - b[1] for b in raw_boxes]
    row_tol = max(8.0, 0.5 * float(np.median(heights)))
    raw_boxes.sort(key=lambda b: (b[1], b[0]))
    rows: list[list[tuple[int, int, int, int]]] = []
    for box in raw_boxes:
        cy = 0.5 * (box[1] + box[3])
        placed = False
        for row in rows:
            row_cy = float(np.mean([0.5 * (b[1] + b[3]) for b in row]))
            if abs(cy - row_cy) <= row_tol:
                row.append(box)
                placed = True
                break
        if not placed:
            rows.append([box])

    ordered: list[tuple[int, int, int, int]] = []
    for row in sorted(rows, key=lambda r: min(b[1] for b in r)):
        row.sort(key=lambda b: b[0])
        ordered.extend(row)
    return ordered


def _preprocess_rec(crop_rgb: np.ndarray) -> np.ndarray:
    """RGB crop -> float32 `(1, 3, 64, W)` normalized to `[-1, 1]` for VieSVTR."""
    h, w = crop_rgb.shape[:2]
    nw = int(math.ceil(_REC_HEIGHT * float(w) / max(1.0, float(h))))
    nw = int(math.ceil(nw / _REC_W_STRIDE) * _REC_W_STRIDE)
    tw = max(_REC_W_MIN, min(nw, _REC_W_MAX))
    interp = cv2.INTER_AREA if h > _REC_HEIGHT else cv2.INTER_LINEAR
    resized = cv2.resize(crop_rgb, (tw, _REC_HEIGHT), interpolation=interp)
    x = resized.astype(np.float32).transpose(2, 0, 1)[np.newaxis, ...] / 255.0
    return np.ascontiguousarray((x - 0.5) / 0.5)


class OnnxOCREngine:
    """Real ONNX OCR engine: PP-OCRv3 DBNet detection + VieSVTR v7 Vietnamese CTC."""

    def __init__(
        self,
        det_model: PinnedModel[ort.InferenceSession] = OCR_DET_MODEL,
        rec_model: PinnedModel[ort.InferenceSession] = OCR_REC_MODEL,
    ) -> None:
        self._det = det_model
        self._rec = rec_model

    @property
    def version(self) -> str:
        return self._rec.version

    def extract_lines(self, img: Image.Image, t: Timer) -> list[TextLine]:
        det_sess = self._det.get(t)
        rec_sess = self._rec.get(t)

        with t.stage("card_detect"):
            det = detect_card(img)
            card_img = _straighten_card(img, det.quad)
            rgb = _suppress_red_overlay(np.asarray(card_img, dtype=np.uint8))
            orig_h, orig_w = rgb.shape[:2]

        with t.stage("ocr_detect"):
            det_blob, sx, sy = _preprocess_det(rgb)
            det_in = det_sess.get_inputs()[0].name
            (prob_map,) = det_sess.run(None, {det_in: det_blob})
            boxes = _postprocess_det(np.asarray(prob_map), sx, sy, orig_w, orig_h)

        rec_in = rec_sess.get_inputs()[0].name
        lines: list[TextLine] = []
        with t.stage("ocr_rec"):
            for x1, y1, x2, y2 in boxes:
                crop = rgb[y1:y2, x1:x2]
                if crop.size == 0:
                    continue
                rec_blob = _preprocess_rec(crop)
                (logits,) = rec_sess.run(None, {rec_in: rec_blob})
                text, conf = decode_ctc_greedy(np.asarray(logits))
                if text:
                    lines.append(
                        TextLine(
                            text=text,
                            confidence=conf,
                            box=(float(x1), float(y1), float(x2), float(y2)),
                        )
                    )
        return lines


# ---- Vietnamese CCCD Field Parser ----------------------------------------------------------

_NOISE_LINE_RE = re.compile(
    r"(mẫu\s*/\s*specimen|specimen|synthetic|cộng\s*hòa\s*xã\s*hội|"
    r"độc\s*lập\s*[-–]?\s*tự\s*do|thẻ\s*mẫu\s*thử\s*nghiệm|"
    r"thế\s*m[âa]u\s*th[ứử]\s*nghi[êệ]m|"
    r"căn\s*cước\s*công\s*dân|citizen\s*identity\s*card|socialist\s*republic)",
    re.IGNORECASE,
)
_LABEL_ID_RE = re.compile(
    r"(số\s*định\s*danh(?:\s*/\s*id\s*no\.?)?|id\s*no\.?|số\s*/\s*no\.?)",
    re.IGNORECASE,
)
_LABEL_NAME_RE = re.compile(
    r"(họ\s*và\s*tên(?:\s*/\s*(?:full\s*)?name)?|full\s*name|\bname\b)",
    re.IGNORECASE,
)
_LABEL_DOB_RE = re.compile(
    r"(ngày\s*sinh(?:\s*/\s*(?:date\s*of\s*birth|dob))?|date\s*of\s*birth|\bdob\b)",
    re.IGNORECASE,
)
_LABEL_SEX_RE = re.compile(
    r"(giới\s*tính(?:\s*/\s*sex)?|\bsex\b)",
    re.IGNORECASE,
)
_LABEL_ORIGIN_RE = re.compile(
    r"(nơi\s*đăng\s*ký\s*khai\s*sinh(?:\s*/\s*(?:place\s*of\s*)?origin)?|"
    r"quê\s*quán(?:\s*/\s*(?:place\s*of\s*)?origin)?|place\s*of\s*origin|\borigin\b)",
    re.IGNORECASE,
)
_LABEL_EXPIRY_RE = re.compile(
    r"(có\s*giá\s*trị\s*đến(?:\s*/\s*(?:date\s*of\s*)?expiry)?|"
    r"date\s*of\s*expiry|\bexpiry\b)",
    re.IGNORECASE,
)
_LABEL_ISSUE_RE = re.compile(
    r"(ngày\s*cấp(?:\s*/\s*date\s*of\s*issue)?|date\s*of\s*issue|ngày,?\s*tháng,?\s*năm)",
    re.IGNORECASE,
)
_ANY_LABEL_RE = re.compile(
    r"(số\s*định\s*danh|id\s*no\.?|họ\s*và\s*tên|full\s*name|ngày\s*sinh|"
    r"date\s*of\s*birth|\bdob\b|giới\s*tính|\bsex\b|quốc\s*tịch|nationality|"
    r"quê\s*quán|nơi\s*đăng\s*ký|nơi\s*thường\s*trú|có\s*giá\s*trị\s*đến|"
    r"date\s*of\s*expiry|\bexpiry\b|ngày\s*cấp|date\s*of\s*issue|đặc\s*điểm)",
    re.IGNORECASE,
)

_ID_RE = re.compile(r"(?<!\d)(\d{12})(?!\d)")
_ID_GROUPED_RE = re.compile(
    r"(?<!\d)(\d{3}\s+\d{3}\s+\d{3}\s+\d{3}|\d{4}\s+\d{4}\s+\d{4})(?!\d)"
)
_DATE_RE = re.compile(r"(?<!\d)(\d{2}/\d{2}/\d{4}|\d{4}-\d{2}-\d{2})(?!\d)")
_NO_EXPIRY_RE = re.compile(r"kh[oô]ng\s+th[oờ]i\s+h[aạ]n", re.IGNORECASE)
_VIETNAM_RE = re.compile(r"vi[eệ]t\s*nam", re.IGNORECASE)
_SEX_FEMALE_RE = re.compile(r"(?<!\w)(nữ|nu|female)(?!\w)", re.IGNORECASE)
_SEX_MALE_RE = re.compile(r"(?<!\w)(nam|male)(?!\w)", re.IGNORECASE)
_SEX_STANDALONE_RE = re.compile(r"^(nữ|nu|female|nam|male)$", re.IGNORECASE)
_VALID_NAME_RE = re.compile(r"^[A-Za-zÀ-ỹĐđ\s'\-]{3,}$")


def _strip_noise(text: str) -> str:
    """Normalize NFC and collapse repeated whitespace."""
    cleaned = unicodedata.normalize("NFC", text).replace("\u200b", "")
    return " ".join(cleaned.split())


def _after_colon_or_label(text: str, label_re: re.Pattern[str]) -> str:
    """Return value text appearing after a label / colon on the same line, or ''."""
    if ":" in text:
        after = text.split(":", 1)[1].strip()
        if after and not _ANY_LABEL_RE.search(after):
            return after
    m = label_re.search(text)
    if m:
        tail = text[m.end() :].strip(" :/-–")
        if tail and not _ANY_LABEL_RE.search(tail):
            return tail
    return ""


def _parse_sex(text: str) -> str | None:
    """Parse sex from `text`, explicitly excluding 'VIỆT NAM' header collisions."""
    sanitized = _VIETNAM_RE.sub(" ", text)
    if _SEX_FEMALE_RE.search(sanitized):
        return "Nữ"
    if _SEX_MALE_RE.search(sanitized):
        return "Nam"
    return None


def _extract_id(text: str) -> str | None:
    m = _ID_RE.search(text)
    if m:
        return m.group(1)
    mg = _ID_GROUPED_RE.search(text)
    if mg:
        return "".join(mg.group(1).split())
    return None


def _extract_date(text: str) -> str | None:
    m = _DATE_RE.search(text)
    if not m:
        return None
    raw = m.group(1)
    if parse_date(raw) is not None:
        return raw
    return None


def _clean_watermark(text: str) -> str:
    """Remove synthetic watermark text if an OCR line overlapped with it."""
    t = re.sub(r"mẫu\s*/\s*specimen\s*[-–]?\s*synthetic", "", text, flags=re.IGNORECASE)
    return " ".join(t.split()).strip(" -–/")


class RuleBasedRegexExtractor:
    """Extract structured Vietnamese CCCD fields from OCR lines or raw text."""

    @staticmethod
    def parse_lines(
        lines: list[TextLine],
    ) -> tuple[dict[str, str], dict[str, float]]:
        norm_lines = [
            TextLine(
                text=_strip_noise(line.text),
                confidence=float(np.clip(line.confidence, 0.0, 1.0)),
                box=line.box,
            )
            for line in lines
            if _strip_noise(line.text)
        ]
        fields: dict[str, str] = {}
        confs: dict[str, float] = {}

        def _set(key: str, val: str, conf: float) -> None:
            if key not in fields and val:
                fields[key] = val
                confs[key] = conf

        def _next_value_line(idx: int) -> TextLine | None:
            for j in range(idx + 1, min(idx + 3, len(norm_lines))):
                cand = norm_lines[j]
                if _NOISE_LINE_RE.search(cand.text):
                    continue
                if _ANY_LABEL_RE.search(cand.text):
                    return None
                return cand
            return None

        # Pass 1: Label-anchored extraction (highest precision; prevents date/sex/header swaps)
        for i, line in enumerate(norm_lines):
            txt = line.text
            if _NOISE_LINE_RE.search(txt):
                continue

            if "id_number" not in fields and _LABEL_ID_RE.search(txt):
                found = _extract_id(txt)
                if found:
                    _set("id_number", found, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        found = _extract_id(nxt.text)
                        if found:
                            _set("id_number", found, nxt.confidence)

            if "full_name" not in fields and _LABEL_NAME_RE.search(txt):
                inline = _clean_watermark(_after_colon_or_label(txt, _LABEL_NAME_RE))
                if inline and _VALID_NAME_RE.fullmatch(inline):
                    _set("full_name", inline, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        cand_name = _clean_watermark(nxt.text)
                        if cand_name and _VALID_NAME_RE.fullmatch(cand_name):
                            _set("full_name", cand_name, nxt.confidence)

            if "dob" not in fields and _LABEL_DOB_RE.search(txt):
                d = _extract_date(txt)
                if d:
                    _set("dob", d, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        d = _extract_date(nxt.text)
                        if d:
                            _set("dob", d, nxt.confidence)

            if "sex" not in fields and _LABEL_SEX_RE.search(txt):
                inline = _after_colon_or_label(txt, _LABEL_SEX_RE)
                sx = _parse_sex(inline) if inline else None
                if sx:
                    _set("sex", sx, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        sx = _parse_sex(nxt.text)
                        if sx:
                            _set("sex", sx, nxt.confidence)

            if "expiry_date" not in fields and _LABEL_EXPIRY_RE.search(txt):
                if _NO_EXPIRY_RE.search(txt):
                    _set("expiry_date", "Không thời hạn", line.confidence)
                else:
                    d = _extract_date(txt)
                    if d:
                        _set("expiry_date", d, line.confidence)
                    else:
                        nxt = _next_value_line(i)
                        if nxt is not None:
                            if _NO_EXPIRY_RE.search(nxt.text):
                                _set("expiry_date", "Không thời hạn", nxt.confidence)
                            else:
                                d = _extract_date(nxt.text)
                                if d:
                                    _set("expiry_date", d, nxt.confidence)

            if "issue_date" not in fields and _LABEL_ISSUE_RE.search(txt):
                d = _extract_date(txt)
                if d:
                    _set("issue_date", d, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        d = _extract_date(nxt.text)
                        if d:
                            _set("issue_date", d, nxt.confidence)

            if "place_of_origin" not in fields and _LABEL_ORIGIN_RE.search(txt):
                inline = _clean_watermark(_after_colon_or_label(txt, _LABEL_ORIGIN_RE))
                if inline:
                    _set("place_of_origin", inline, line.confidence)
                else:
                    nxt = _next_value_line(i)
                    if nxt is not None:
                        val = _clean_watermark(nxt.text)
                        if val:
                            _set("place_of_origin", val, nxt.confidence)

        # Pass 2: Safe fallbacks for any unlabelled lines (never match header/noise)
        if "id_number" not in fields:
            for line in norm_lines:
                if _NOISE_LINE_RE.search(line.text):
                    continue
                found = _extract_id(line.text)
                if found:
                    _set("id_number", found, line.confidence)
                    break

        if "expiry_date" not in fields:
            for line in norm_lines:
                if _NO_EXPIRY_RE.search(line.text):
                    _set("expiry_date", "Không thời hạn", line.confidence)
                    break

        if "sex" not in fields:
            for line in norm_lines:
                if _NOISE_LINE_RE.search(line.text):
                    continue
                if _SEX_STANDALONE_RE.fullmatch(line.text):
                    sx = _parse_sex(line.text)
                    if sx:
                        _set("sex", sx, line.confidence)
                        break

        # Date fallback: collect remaining valid dates (excluding issue_date lines),
        # pick earliest as dob and latest (after dob) as expiry_date
        if "dob" not in fields or "expiry_date" not in fields:
            dated: list[tuple[date, str, float]] = []
            for line in norm_lines:
                if _NOISE_LINE_RE.search(line.text) or _LABEL_ISSUE_RE.search(
                    line.text
                ):
                    continue
                for m in _DATE_RE.finditer(line.text):
                    raw = m.group(1)
                    if raw == fields.get("issue_date"):
                        continue
                    parsed = parse_date(raw)
                    if parsed is not None:
                        dated.append((parsed, raw, line.confidence))
            dated.sort(key=lambda item: item[0])
            if "dob" not in fields and dated:
                _set("dob", dated[0][1], dated[0][2])
            if "expiry_date" not in fields and len(dated) >= 2:
                if dated[-1][1] != fields.get("dob"):
                    _set("expiry_date", dated[-1][1], dated[-1][2])

        return fields, confs

    @staticmethod
    def parse_raw_text(text: str) -> dict[str, str]:
        """Parse raw multi-line text into structured CCCD fields."""
        lines = [
            TextLine(text=ln, confidence=1.0) for ln in text.splitlines() if ln.strip()
        ]
        fields, _ = RuleBasedRegexExtractor.parse_lines(lines)
        return fields


# ---- Check #2 ------------------------------------------------------------------------------


def _mask_id(raw_id: str) -> str:
    return ("***" + raw_id[-3:]) if len(raw_id) >= 3 else "***"


def _build_safe_evidence(
    *,
    detected_keys: list[str],
    missing_required: list[str],
    confidences: Mapping[str, float],
    id_masked: str,
    mean_conf: float,
    sides_scanned: list[str],
    total_lines: int,
) -> dict[str, Any]:
    """Assemble strictly non-PII evidence. It never receives raw OCR field values, so it cannot
    put one in; `tests/safety/test_ocr_privacy.py` holds the keys and scans the output."""
    evidence: dict[str, Any] = {
        "fields_detected": sorted(detected_keys),
        "missing_fields": list(missing_required),
        "field_confidences": {
            k: round(float(v), 4) for k, v in sorted(confidences.items())
        },
        "id_masked": id_masked,
        "mean_confidence": round(mean_conf, 4),
        "sides_scanned": list(sides_scanned),
        "lines_detected": int(total_lines),
    }
    return evidence


class OCRCheck(ScoredCheck):
    name = "ocr"
    number = 2

    def __init__(
        self,
        engine: OCREngine | None = None,
        store: Callable[[], ImageStore] = open_store,
    ) -> None:
        self._engine: OCREngine = engine or OnnxOCREngine()
        self._store = store
        self.model_version = self._engine.version

    def _score(self, inp: CheckInput, t: Timer) -> Score:
        front_id = inp.refs.get("card_front")
        back_id = inp.refs.get("card_back")
        if front_id is None and back_id is None:
            raise CheckFailure("MISSING_INPUT")

        store = self._store()
        fields: dict[str, str] = {}
        confidences: dict[str, float] = {}
        sides_scanned: list[str] = []
        total_lines = 0

        for side_name, cap_id in (("front", front_id), ("back", back_id)):
            if cap_id is None:
                continue
            with t.stage(f"load_{side_name}"):
                try:
                    card = load_card(store, cap_id)
                    img = load_image(store, card.image)
                except StoreError, ValueError:
                    raise CheckFailure("IMAGE_UNREADABLE")

            lines = self._engine.extract_lines(img, t)
            sides_scanned.append(side_name)
            total_lines += len(lines)
            side_fields, side_confs = RuleBasedRegexExtractor.parse_lines(lines)
            for k, v in side_fields.items():
                if k not in fields:
                    fields[k] = v
                    confidences[k] = side_confs.get(k, 0.0)

        if not fields:
            raise CheckFailure("UNREADABLE_FIELD")

        # Hand raw fields only to the encrypted CardField sink, then discard raw values
        # immediately before assembling evidence so raw PII cannot leak into CheckResult.
        sink = _field_sink.get()
        primary_capture = front_id or back_id
        if sink is not None and primary_capture is not None:
            sink.save(
                case_id=inp.subject_id,
                capture_id=primary_capture,
                fields=fields,
                confidences=confidences,
            )

        detected_keys = [k for k, v in fields.items() if v]
        missing_required = [k for k in REQUIRED_FIELDS if not fields.get(k)]
        masked_id = _mask_id(fields.get("id_number", ""))

        detected_set = set(detected_keys)
        field_confs = [
            confidences.get(k, 0.0) if k in detected_set else 0.0
            for k in REQUIRED_FIELDS
        ]
        mean_conf = float(np.mean(field_confs)) if field_confs else 0.0

        evidence = _build_safe_evidence(
            detected_keys=detected_keys,
            missing_required=missing_required,
            confidences=confidences,
            id_masked=masked_id,
            mean_conf=mean_conf,
            sides_scanned=sides_scanned,
            total_lines=total_lines,
        )
        return Score(
            value=float(np.clip(mean_conf, 0.0, 1.0)),
            reasons=[],
            evidence=evidence,
        )

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        """Run OCR and emit status and reason codes strictly from `cfg`."""
        t = Timer()
        try:
            s = self._score(inp, t)
        except CheckFailure as e:
            return check_result(
                self.name,
                cfg,
                t,
                status="error",
                score=None,
                reasons=[e.code],
                evidence={},
                model_version=self.model_version,
            )

        if cfg.threshold is None:
            return check_result(
                self.name,
                cfg,
                t,
                status="error",
                score=s.value,
                reasons=["THRESHOLD_NOT_SET"],
                evidence=s.evidence,
                model_version=self.model_version,
            )

        status = status_from_score(s.value, cfg)
        reasons: list[str] = []
        if s.evidence.get("missing_fields"):
            reasons.append("MISSING_REQUIRED_FIELDS")
        if status != "pass":
            reasons.append("OCR_UNCERTAIN")
        return check_result(
            self.name,
            cfg,
            t,
            status=status,
            score=s.value,
            reasons=sorted(set(reasons)),
            evidence=s.evidence,
            model_version=self.model_version,
        )
