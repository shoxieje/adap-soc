"""Pure Python 3.10+ pre/post-processing helpers for `ekyc_pipeline` BLS.

All numerical formulas, thresholds fallback shape, OCR regex parsing, SCRFD decoding,
ArcFace alignment, active liveness pose rules, and ImageNet/CLIP normalizations match
`backend/ekyc/checks/` verbatim.
"""

from __future__ import annotations

import io
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

import cv2
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError

Quad = tuple[tuple[float, float], ...]

DEFAULT_THRESHOLDS: dict[str, dict[str, Any]] = {
    "quality_gate": {"direction": "higher_is_safer", "threshold": 0.5, "grey_zone": None, "hard_threshold": None},
    "ocr": {"direction": "higher_is_safer", "threshold": 0.75, "grey_zone": [0.6, 0.75], "hard_threshold": None},
    "cccd_rules": {"direction": "higher_is_safer", "threshold": None, "grey_zone": None, "hard_threshold": None},
    "forgery": {"direction": "higher_is_riskier", "threshold": 0.2892, "grey_zone": None, "hard_threshold": 0.9988},
    "face_match": {"direction": "higher_is_safer", "threshold": 0.2925, "grey_zone": [0.1928, 0.2925], "hard_threshold": None},
    "liveness": {"direction": "higher_is_safer", "threshold": 0.8187, "grey_zone": None, "hard_threshold": None},
    "deepfake": {"direction": "higher_is_riskier", "threshold": 0.5, "grey_zone": None, "hard_threshold": None},
}


def decode_image(raw: bytes) -> Image.Image:
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise ValueError("IMAGE_UNREADABLE") from exc
    return ImageOps.exif_transpose(img).convert("RGB")


def array_to_quad(arr: np.ndarray) -> Quad | None:
    a = np.asarray(arr, dtype=np.float64).reshape(4, 2)
    if np.isnan(a).any():
        return None
    return tuple((float(x), float(y)) for x, y in a)


def status_from_score(score: float, cfg: dict[str, Any]) -> str:
    threshold = cfg.get("threshold")
    if threshold is None:
        raise ValueError("threshold not set")
    safer = cfg.get("direction") == "higher_is_safer"
    hard_threshold = cfg.get("hard_threshold")
    if hard_threshold is not None:
        if (safer and score <= float(hard_threshold)) or (
            not safer and score >= float(hard_threshold)
        ):
            return "hard_fail"
    grey_zone = cfg.get("grey_zone")
    if grey_zone is not None:
        low, high = float(grey_zone[0]), float(grey_zone[1])
        if low <= score <= high:
            return "grey"
    passed = score >= float(threshold) if safer else score < float(threshold)
    return "pass" if passed else "fail"


def make_check_result(
    name: str,
    cfg: dict[str, Any],
    *,
    status: str,
    score: float | None,
    reasons: list[str],
    evidence: dict[str, Any],
    model_version: str,
    latency_ms: int,
    timings_ms: dict[str, int] | None = None,
) -> dict[str, Any]:
    gz = cfg.get("grey_zone")
    return {
        "check": name,
        "score": score,
        "direction": cfg.get("direction", "higher_is_safer"),
        "threshold": cfg.get("threshold"),
        "grey_zone": [float(gz[0]), float(gz[1])] if gz is not None else None,
        "status": status,
        "reasons": reasons,
        "evidence": evidence,
        "model_version": model_version,
        "latency_ms": max(0, int(latency_ms)),
        "timings_ms": timings_ms or {},
    }


# ---- OCR helpers (Check #2) -----------------------------------------------------------------

REQUIRED_FIELDS = ("id_number", "full_name", "dob", "sex", "expiry_date")

VIETOCR_VOCAB = (
    "aAàÀảẢãÃáÁạẠăĂằẰẳẲẵẴắẮặẶâÂầẦẩẨẫẪấẤậẬbBcCdDđĐeEèÈẻẺẽẼéÉẹẸêÊềỀểỂễỄếẾệỆ"
    "fFgGhHiIìÌỉỈĩĨíÍịỊjJkKlLmMnNoOòÒỏỎõÕóÓọỌôÔồỒổỔỗỖốỐộỘơƠờỜởỞỡỠớỚợỢpPqQrR"
    "sStTuUùÙủỦũŨúÚụỤưƯừỪửỬữỮứỨựỰvVwWxXyYỳỲỷỶỹỸýÝỵỴzZ0123456789"
    "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~ "
)

_DET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_DET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
_DET_MAX_SIDE = 960
_DET_BIN_THRESH = 0.3
_DET_BOX_THRESH = 0.5
_DET_UNCLIP_RATIO = 1.65

_REC_HEIGHT = 64
_REC_W_STRIDE = 4
_REC_W_MIN = 32
_REC_W_MAX = 1600


@dataclass(frozen=True)
class TextLine:
    text: str
    confidence: float
    box: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)


def _parse_date(text: str) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def decode_ctc_greedy(logits: np.ndarray) -> tuple[str, float]:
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


def straighten_card_ocr(img: Image.Image, quad: Quad | None) -> Image.Image:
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


def suppress_red_overlay(rgb: np.ndarray) -> np.ndarray:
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


def preprocess_ocr_det(rgb: np.ndarray) -> tuple[np.ndarray, float, float]:
    h, w = rgb.shape[:2]
    scale = min(1.0, _DET_MAX_SIDE / float(max(h, w)))
    nh = max(32, int(round(h * scale / 32.0)) * 32)
    nw = max(32, int(round(w * scale / 32.0)) * 32)
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
    bgr = resized[:, :, ::-1]
    x = (bgr.astype(np.float32) / 255.0 - _DET_MEAN) / _DET_STD
    blob = np.ascontiguousarray(x.transpose(2, 0, 1)[np.newaxis, ...])
    return blob, w / float(nw), h / float(nh)


def postprocess_ocr_det(
    prob_map: np.ndarray, sx: float, sy: float, orig_w: int, orig_h: int
) -> list[tuple[int, int, int, int]]:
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
        roi_mask = np.zeros((bh, bw), dtype=np.uint8)
        shifted = cnt - np.array([[[x, y]]])
        cv2.fillPoly(roi_mask, [shifted], 1)
        roi_prob = pmap[y : y + bh, x : x + bw]
        score = float(cv2.mean(roi_prob, mask=roi_mask)[0])
        if score < _DET_BOX_THRESH:
            continue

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
        if x2 - x1 >= 8 and 8 <= (y2 - y1) <= max_line_h:
            raw_boxes.append((x1, y1, x2, y2))

    if not raw_boxes:
        return []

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


def preprocess_ocr_rec(crop_rgb: np.ndarray) -> np.ndarray:
    h, w = crop_rgb.shape[:2]
    nw = int(math.ceil(_REC_HEIGHT * float(w) / max(1.0, float(h))))
    nw = int(math.ceil(nw / _REC_W_STRIDE) * _REC_W_STRIDE)
    tw = max(_REC_W_MIN, min(nw, _REC_W_MAX))
    interp = cv2.INTER_AREA if h > _REC_HEIGHT else cv2.INTER_LINEAR
    resized = cv2.resize(crop_rgb, (tw, _REC_HEIGHT), interpolation=interp)
    x = resized.astype(np.float32).transpose(2, 0, 1)[np.newaxis, ...] / 255.0
    return np.ascontiguousarray((x - 0.5) / 0.5)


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
    cleaned = unicodedata.normalize("NFC", text).replace("\u200b", "")
    return " ".join(cleaned.split())


def _after_colon_or_label(text: str, label_re: re.Pattern[str]) -> str:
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
    if _parse_date(raw) is not None:
        return raw
    return None


def _clean_watermark(text: str) -> str:
    t = re.sub(r"mẫu\s*/\s*specimen\s*[-–]?\s*synthetic", "", text, flags=re.IGNORECASE)
    return " ".join(t.split()).strip(" -–/")


class RuleBasedRegexExtractor:
    """Extract structured Vietnamese CCCD fields from OCR lines."""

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

        if "dob" not in fields or "expiry_date" not in fields:
            dated: list[tuple[date, str, float]] = []
            for line in norm_lines:
                if _NOISE_LINE_RE.search(line.text) or _LABEL_ISSUE_RE.search(line.text):
                    continue
                for m in _DATE_RE.finditer(line.text):
                    raw = m.group(1)
                    if raw == fields.get("issue_date"):
                        continue
                    parsed = _parse_date(raw)
                    if parsed is not None:
                        dated.append((parsed, raw, line.confidence))
            dated.sort(key=lambda item: item[0])
            if "dob" not in fields and dated:
                _set("dob", dated[0][1], dated[0][2])
            if "expiry_date" not in fields and len(dated) >= 2:
                if dated[-1][1] != fields.get("dob"):
                    _set("expiry_date", dated[-1][1], dated[-1][2])

        return fields, confs


def mask_id(raw_id: str) -> str:
    return ("***" + raw_id[-3:]) if len(raw_id) >= 3 else "***"


def build_safe_ocr_evidence(
    *,
    detected_keys: list[str],
    missing_required: list[str],
    confidences: dict[str, float],
    id_masked: str,
    mean_conf: float,
    sides_scanned: list[str],
    total_lines: int,
) -> dict[str, Any]:
    return {
        "fields_detected": sorted(detected_keys),
        "missing_fields": list(missing_required),
        "field_confidences": {k: round(float(v), 4) for k, v in sorted(confidences.items())},
        "id_masked": id_masked,
        "mean_confidence": round(mean_conf, 4),
        "sides_scanned": list(sides_scanned),
        "lines_detected": int(total_lines),
    }


# ---- Forgery helpers (Check #4) -------------------------------------------------------------

FORGERY_CLASSES = ("genuine", "recapture", "edit")
FORGERY_INPUT_SIZE = (768, 480)
_IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def straighten_forgery(img: Image.Image, quad: Quad | None = None) -> Image.Image:
    rgb = img.convert("RGB")
    if quad is None:
        return rgb.resize(FORGERY_INPUT_SIZE, Image.Resampling.BICUBIC)
    (tlx, tly), (trx, try_), (brx, bry), (blx, bly) = quad
    return rgb.transform(
        FORGERY_INPUT_SIZE,
        Image.Transform.QUAD,
        (tlx, tly, blx, bly, brx, bry, trx, try_),
        Image.Resampling.BICUBIC,
    )


def forgery_model_input(card: Image.Image) -> np.ndarray:
    x = np.asarray(card.convert("RGB"), dtype=np.float32) / 255.0
    return np.ascontiguousarray(((x - _IMAGENET_MEAN) / _IMAGENET_STD).transpose(2, 0, 1))


def softmax_if_needed(raw: np.ndarray) -> np.ndarray:
    arr = np.asarray(raw, dtype=np.float32).reshape(-1)
    if not np.isclose(float(np.sum(arr)), 1.0, atol=1e-2):
        shifted = arr - float(np.max(arr))
        exp_raw = np.exp(shifted)
        return (exp_raw / float(np.sum(exp_raw))).astype(np.float32)
    return arr


def forgery_attack_score(probs: np.ndarray) -> float:
    return float(np.clip(1.0 - float(probs[0]), 0.0, 1.0))


# ---- Face & Liveness helpers (Checks #5, #6) ------------------------------------------------

LEFT_EYE, RIGHT_EYE, NOSE, LEFT_MOUTH, RIGHT_MOUTH = range(5)
SCRFD_OUT_NAMES = ("448", "471", "494", "451", "474", "497", "454", "477", "500")
ARCFACE_REF = np.array(
    [
        [38.2946, 51.6963],
        [73.5318, 51.5014],
        [56.0252, 71.7366],
        [41.5493, 92.3655],
        [70.7299, 92.2041],
    ]
)


@dataclass(frozen=True)
class Face:
    box: tuple[float, float, float, float]
    landmarks: tuple[tuple[float, float], ...]
    score: float

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.box
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


@dataclass(frozen=True)
class Pose:
    yaw: float
    pitch: float


def head_pose(face: Face) -> Pose:
    pts = np.asarray(face.landmarks, dtype=np.float64)
    eyes = (pts[LEFT_EYE] + pts[RIGHT_EYE]) / 2
    mouth = (pts[LEFT_MOUTH] + pts[RIGHT_MOUTH]) / 2
    dx, dy = pts[RIGHT_EYE] - pts[LEFT_EYE]
    roll = np.arctan2(dy, dx)
    c, s = np.cos(-roll), np.sin(-roll)
    rot = np.array([[c, -s], [s, c]])
    nose = rot @ (pts[NOSE] - eyes)
    mouth_r = rot @ (mouth - eyes)
    scale = float(np.hypot(*mouth_r))
    mouth_y = float(mouth_r[1])
    if not (scale >= 1e-6 and abs(mouth_y) >= 1e-6):
        return Pose(yaw=0.0, pitch=0.0)
    yaw, pitch = float(nose[0] / scale), float(nose[1] / mouth_y)
    if not (math.isfinite(yaw) and math.isfinite(pitch)):
        return Pose(yaw=0.0, pitch=0.0)
    return Pose(yaw=yaw, pitch=pitch)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.clip(np.dot(a, b), -1.0, 1.0))


def l2_normalize(v: np.ndarray) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64).reshape(-1)
    return arr / max(float(np.linalg.norm(arr)), 1e-12)


def similarity_transform(src: np.ndarray, dst: np.ndarray) -> np.ndarray:
    src_mean, dst_mean = src.mean(axis=0), dst.mean(axis=0)
    src_c, dst_c = src - src_mean, dst - dst_mean
    u, s, vt = np.linalg.svd(dst_c.T @ src_c / len(src))
    d = np.diag([1.0, np.sign(np.linalg.det(u) * np.linalg.det(vt))])
    rot = u @ d @ vt
    scale = float(np.trace(np.diag(s) @ d) / src_c.var(axis=0).sum())
    shift = dst_mean - scale * rot @ src_mean
    return np.hstack([scale * rot, shift[:, None]])


def align_face(img: Image.Image, face: Face, size: int = 112) -> Image.Image:
    m = similarity_transform(np.asarray(face.landmarks), ARCFACE_REF * size / 112)
    a_inv = np.linalg.inv(m[:, :2])
    t_inv = -a_inv @ m[:, 2]
    coeffs = (a_inv[0, 0], a_inv[0, 1], t_inv[0], a_inv[1, 0], a_inv[1, 1], t_inv[1])
    return img.transform(
        (size, size), Image.Transform.AFFINE, coeffs, Image.Resampling.BILINEAR
    )


def _nms(boxes: np.ndarray, scores: np.ndarray, iou: float) -> list[int]:
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size:
        i = int(order[0])
        keep.append(i)
        xx1 = np.maximum(boxes[i, 0], boxes[order[1:], 0])
        yy1 = np.maximum(boxes[i, 1], boxes[order[1:], 1])
        xx2 = np.minimum(boxes[i, 2], boxes[order[1:], 2])
        yy2 = np.minimum(boxes[i, 3], boxes[order[1:], 3])
        inter = np.maximum(0.0, xx2 - xx1) * np.maximum(0.0, yy2 - yy1)
        area = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
        overlap = inter / (area[i] + area[order[1:]] - inter)
        order = order[1:][overlap <= iou]
    return keep


def preprocess_scrfd(img: Image.Image, input_size: int) -> tuple[np.ndarray, float]:
    scale = input_size / max(img.size)
    w, h = max(1, round(img.width * scale)), max(1, round(img.height * scale))
    canvas = np.zeros((input_size, input_size, 3), dtype=np.float32)
    canvas[:h, :w] = np.asarray(img.resize((w, h), Image.Resampling.BILINEAR))
    blob = np.ascontiguousarray(((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None])
    return blob, scale


def decode_scrfd(
    outputs: list[np.ndarray],
    input_size: int,
    scale: float,
    min_score: float = 0.5,
    nms_iou: float = 0.4,
) -> list[Face]:
    strides = (8, 16, 32)
    boxes, scores, kps = [], [], []
    for i, stride in enumerate(strides):
        cells = input_size // stride
        ys, xs = np.mgrid[:cells, :cells]
        centers = np.stack([xs, ys], axis=-1).reshape(-1, 2).astype(np.float32) * stride
        centers = np.repeat(centers, 2, axis=0)
        sc = outputs[i].reshape(-1)
        dist = outputs[i + 3].reshape(-1, 4) * stride
        off = outputs[i + 6].reshape(-1, 5, 2) * stride
        keep = sc >= min_score
        c = centers[keep]
        d = dist[keep]
        boxes.append(np.hstack([c - d[:, :2], c + d[:, 2:]]))
        scores.append(sc[keep])
        kps.append(c[:, None, :] + off[keep])
    b, s, k = np.concatenate(boxes), np.concatenate(scores), np.concatenate(kps)
    keep_idx = _nms(b, s, nms_iou) if len(s) else []
    b, s, k = b[keep_idx], s[keep_idx], k[keep_idx]

    faces: list[Face] = []
    for i in range(len(s)):
        x1, y1, x2, y2 = (float(v) for v in b[i] / scale)
        faces.append(
            Face(
                box=(x1, y1, x2, y2),
                landmarks=tuple((float(x), float(y)) for x, y in k[i] / scale),
                score=float(s[i]),
            )
        )
    return sorted(faces, key=lambda f: f.area, reverse=True)


def preprocess_arcface(img: Image.Image, face: Face) -> np.ndarray:
    crop = np.asarray(align_face(img, face), dtype=np.float32)
    return np.ascontiguousarray(((crop - 127.5) / 127.5).transpose(2, 0, 1))


# Active liveness rules & passive spoof
TURN = 0.15
LOOK_UP = 0.10
CENTRE = 0.5
MIN_HOLD = 2
MAX_STEP = 0.5
SLOT_MS = 100
MAX_GAP_MS = 500
ACTIONS = ("turn_left", "turn_right", "look_up")
STRAIGHT = "straight"

MIN_FACE_SHARE = 0.8
MAX_CROWDED_SHARE = 0.1
ID_FRAMES = 8
SAME_PERSON = 0.1928
PASSIVE_QUANTILE = 0.25
MIN_PASSIVE_FRAMES = 3
AUDIT_FRAMES = 4

LIVE1_SIZE = 224
CROP_SCALE = 2.7


def label_pose(p: Pose, straight: Pose) -> str | None:
    turn = (p.yaw - straight.yaw) / TURN
    up = (straight.pitch - p.pitch) / LOOK_UP
    if abs(turn) < CENTRE and abs(up) < CENTRE:
        return STRAIGHT
    if abs(turn) >= 1 and abs(turn) >= up:
        return "turn_left" if turn > 0 else "turn_right"
    if up >= 1:
        return "look_up"
    return None


@dataclass(frozen=True)
class Performed:
    action: str
    peak: int


def _pose_distance(p: Pose, straight: Pose) -> float:
    return max(abs(p.yaw - straight.yaw) / TURN, abs(p.pitch - straight.pitch) / LOOK_UP)


def performed_actions(
    labels: list[str | None], poses: list[Pose], straight: Pose
) -> list[Performed]:
    runs: list[tuple[str, int, int]] = []
    for i, lab in enumerate(labels):
        if lab is not None and runs and runs[-1][0] == lab and runs[-1][2] == i - 1:
            runs[-1] = (lab, runs[-1][1], i)
        elif lab is not None:
            runs.append((lab, i, i))
    out: list[Performed] = []
    for lab, a, b in runs:
        if lab == STRAIGHT or b - a + 1 < MIN_HOLD:
            continue
        peak = max(range(a, b + 1), key=lambda i: _pose_distance(poses[i], straight))
        if out and out[-1].action == lab:
            if _pose_distance(poses[peak], straight) > _pose_distance(
                poses[out[-1].peak], straight
            ):
                out[-1] = Performed(lab, peak)
            continue
        out.append(Performed(lab, peak))
    return out


def max_step(poses: list[Pose], t_ms: list[int]) -> float:
    steps = [
        max(abs(b.yaw - a.yaw), abs(b.pitch - a.pitch))
        * (SLOT_MS / max(tb - ta, SLOT_MS) if tb - ta <= MAX_GAP_MS else 1.0)
        for a, b, ta, tb in zip(poses, poses[1:], t_ms, t_ms[1:])
    ]
    return max(steps, default=0.0)


def challenge_reasons(
    expected: list[str], performed: list[Performed], step: float
) -> list[str]:
    asked = [a for a in expected if a != STRAIGHT]
    done = [p.action for p in performed]
    reasons: list[str] = []
    if done != asked:
        if sorted(done) == sorted(asked):
            reasons.append("CHALLENGE_WRONG_ORDER")
        else:
            reasons.append("CHALLENGE_NOT_PERFORMED")
    if step > MAX_STEP:
        reasons.append("POSE_JUMP")
    return reasons


def pick_frames(n: int, most: int) -> list[int]:
    if n <= most:
        return list(range(n))
    if most < 2:
        return [0][:most]
    return sorted({round(i * (n - 1) / (most - 1)) for i in range(most)})


def spoof_crop(
    img: Image.Image, face: Face, scale: float = CROP_SCALE, size: int = LIVE1_SIZE
) -> Image.Image:
    x1, y1, x2, y2 = face.box
    bw, bh = max(1.0, x2 - x1), max(1.0, y2 - y1)
    s = min((img.height - 1) / bh, (img.width - 1) / bw, scale)
    w, h = bw * s, bh * s
    left = min(max(0.0, x1 + bw / 2 - w / 2), img.width - 1 - w)
    top = min(max(0.0, y1 + bh / 2 - h / 2), img.height - 1 - h)
    return img.crop((int(left), int(top), int(left + w) + 1, int(top + h) + 1)).resize(
        (size, size), Image.Resampling.BILINEAR
    )


def preprocess_live1(img: Image.Image, face: Face) -> np.ndarray:
    rgb = np.asarray(spoof_crop(img, face, size=LIVE1_SIZE), dtype=np.float32)
    x = (rgb / 255.0 - _IMAGENET_MEAN) / _IMAGENET_STD
    return np.ascontiguousarray(x.transpose(2, 0, 1))


# ---- Deepfake helpers (Check #7) ------------------------------------------------------------

DEEPFAKE_FRAMES = 8
_DF_SHORT_EDGE = 440
_DF_CROP = 384
_CLIP_MEAN = np.array([0.48145466, 0.4578275, 0.40821073], dtype=np.float32)
_CLIP_STD = np.array([0.26862954, 0.26130258, 0.27577711], dtype=np.float32)


def preprocess_deepfake(img: Image.Image) -> np.ndarray:
    scale = _DF_SHORT_EDGE / min(img.size)
    w, h = round(img.width * scale), round(img.height * scale)
    resized = img.resize((w, h), Image.Resampling.BICUBIC)
    left, top = (w - _DF_CROP) // 2, (h - _DF_CROP) // 2
    arr = np.asarray(resized.crop((left, top, left + _DF_CROP, top + _DF_CROP)), dtype=np.float32)
    return np.ascontiguousarray((((arr / 255.0) - _CLIP_MEAN) / _CLIP_STD).transpose(2, 0, 1))
