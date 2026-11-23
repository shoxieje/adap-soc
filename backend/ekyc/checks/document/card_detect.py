"""Card boundary detection and card-likeness checks shared by #1, #2, and #4.

Under D-033, the browser uploads the full uncropped camera frame, whereas synthetic
cards and some benchmark images are already tightly cropped to the card itself.
`detect_card` locates an ID-1 card quadrilateral (85.6 x 54 mm, aspect ~1.585)
inside uncropped frames and distinguishes real/synthetic cards from blank frames,
random noise, and severely cropped fragments.
"""

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from ekyc.checks.document.forgery_features import Quad

ID1_ASPECT = 85.6 / 54.0  # ~1.5852
DETECT_MAX_SIDE = 480
MIN_CARD_LONG_PX = 600.0  # ~7 px/mm; below this OCR (#2) and #4 degrade sharply
MIN_CARD_SHORT_PX = 360.0
SIDE_SAMPLES = 20
SIDE_END_SKIP = 0.08


@dataclass(frozen=True)
class CardDetection:
    """Result of locating and validating an ID-1 card inside an image."""

    quad: Quad | None  # TL, TR, BR, BL in original image pixels; None = full frame
    is_full_frame: bool
    card_width: float  # long edge in original image pixels
    card_height: float  # short edge in original image pixels
    area_ratio: float  # card area / frame area in (0, 1]
    aspect_ratio: float  # card_width / card_height
    is_card_like: bool  # False for random noise or blank/featureless frames
    clipped: bool  # True if a detected corner extends outside the frame
    spatial_corr: float  # lag-1 pixel autocorrelation (noise ~0, cards > 0.5)
    texture_ratio: float  # share of 8x8 tiles with structure


def _order_quad(pts: np.ndarray) -> np.ndarray:
    """Order 4 (x, y) points clockwise starting from top-left (TL, TR, BR, BL)."""
    arr = np.asarray(pts, dtype=np.float64).reshape(4, 2)
    center = arr.mean(axis=0)
    angles = np.arctan2(arr[:, 1] - center[1], arr[:, 0] - center[0])
    ordered = arr[np.argsort(angles)]  # clockwise in image coords (y down)
    # Start at the corner closest to top-left (minimum x + y)
    start = int(np.argmin(ordered[:, 0] + ordered[:, 1]))
    rolled = np.roll(ordered, -start, axis=0)
    # Ensure clockwise winding via signed area (> 0 in y-down image coordinates)
    x, y = rolled[:, 0], rolled[:, 1]
    signed_area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    if signed_area < 0:
        rolled = np.array([rolled[0], rolled[3], rolled[2], rolled[1]])
    return rolled


def _polygon_area(quad: np.ndarray) -> float:
    x, y = quad[:, 0], quad[:, 1]
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


def _well_shaped(quad: np.ndarray) -> bool:
    """Convex quadrilateral with all interior angles in [60, 120] degrees."""
    sign = 0.0
    for i in range(4):
        p = quad[(i - 1) % 4]
        q = quad[i]
        r = quad[(i + 1) % 4]
        a = p - q
        b = r - q
        na = float(np.hypot(a[0], a[1]))
        nb = float(np.hypot(b[0], b[1]))
        if na < 1e-3 or nb < 1e-3:
            return False
        cross = float(a[0] * b[1] - a[1] * b[0])
        s = float(np.sign(cross))
        if s == 0.0 or (sign != 0.0 and s != sign):
            return False
        sign = s
        cos_ang = float(np.clip(np.dot(a, b) / (na * nb), -1.0, 1.0))
        angle = float(np.degrees(np.arccos(cos_ang)))
        if angle < 60.0 or angle > 120.0:
            return False
    return True


def _side_support_and_contrast(
    gx: np.ndarray,
    gy: np.ndarray,
    mag: np.ndarray,
    gray: np.ndarray,
    lab: np.ndarray,
    edge_thr: float,
    a: np.ndarray,
    b: np.ndarray,
) -> tuple[float, float, float]:
    """Return (gradient_support, signed_luma_contrast, lab_color_delta) along edge a->b."""
    h, w = gray.shape
    vec = b - a
    length = float(np.hypot(vec[0], vec[1]))
    if length < 1e-3:
        return 0.0, 0.0, 0.0
    # Inward normal for clockwise (TL, TR, BR, BL) in y-down image coordinates
    nx = -vec[1] / length
    ny = vec[0] / length
    ts = np.linspace(SIDE_END_SKIP, 1.0 - SIDE_END_SKIP, SIDE_SAMPLES)
    hits = 0
    luma_diffs: list[float] = []
    lab_diffs: list[float] = []
    cos_min = float(np.cos(np.deg2rad(25.0)))
    for t in ts:
        px = a[0] + vec[0] * t
        py = a[1] + vec[1] * t
        matched = False
        for off in (0, -1, 1, -2, 2, -3, 3):
            x = int(round(px + nx * off))
            y = int(round(py + ny * off))
            if 1 <= x < w - 1 and 1 <= y < h - 1 and mag[y, x] > edge_thr:
                gl = float(np.hypot(gx[y, x], gy[y, x])) + 1e-6
                cos_val = abs(float(gx[y, x] * nx + gy[y, x] * ny) / gl)
                if cos_val >= cos_min:
                    matched = True
                    break
        if matched:
            hits += 1
        ix = int(round(px + nx * 4.0))
        iy = int(round(py + ny * 4.0))
        ox = int(round(px - nx * 4.0))
        oy = int(round(py - ny * 4.0))
        if 0 <= ix < w and 0 <= iy < h and 0 <= ox < w and 0 <= oy < h:
            luma_diffs.append(float(gray[iy, ix]) - float(gray[oy, ox]))
            lab_diffs.append(float(np.linalg.norm(lab[iy, ix] - lab[oy, ox])))
    support = hits / SIDE_SAMPLES
    luma_c = float(np.mean(luma_diffs)) if luma_diffs else 0.0
    lab_c = float(np.mean(lab_diffs)) if lab_diffs else 0.0
    return support, luma_c, lab_c


def _quad_candidates_from_contours(
    binary: np.ndarray, min_area: float, max_area: float
) -> list[np.ndarray]:
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:15]
    quads: list[np.ndarray] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area or area > max_area:
            continue
        peri = cv2.arcLength(cnt, True)
        if peri < 1.0:
            continue
        hull = cv2.convexHull(cnt)
        hull_peri = cv2.arcLength(hull, True)
        for eps in (0.02, 0.035, 0.05):
            approx = cv2.approxPolyDP(hull, eps * hull_peri, True)
            if len(approx) == 4:
                quads.append(_order_quad(approx.reshape(4, 2)))
                break
        rect = cv2.minAreaRect(hull)
        box = cv2.boxPoints(rect)
        quads.append(_order_quad(box))
    return quads


def _intersect_polar(
    rho1: float, theta1: float, rho2: float, theta2: float
) -> tuple[float, float] | None:
    c1, s1 = float(np.cos(theta1)), float(np.sin(theta1))
    c2, s2 = float(np.cos(theta2)), float(np.sin(theta2))
    det = c1 * s2 - s1 * c2
    if abs(det) < 1e-4:
        return None
    x = (rho1 * s2 - rho2 * s1) / det
    y = (rho2 * c1 - rho1 * c2) / det
    return x, y


def _dedup_lines(
    lines: list[tuple[float, float]], rho_tol: float = 10.0, theta_tol: float = 0.10
) -> list[tuple[float, float]]:
    kept: list[tuple[float, float]] = []
    for rho, theta in lines:
        if all(
            abs(rho - kr) > rho_tol or abs(theta - kt) > theta_tol for kr, kt in kept
        ):
            kept.append((rho, theta))
        if len(kept) >= 8:
            break
    return kept


def _quad_candidates_from_hough(
    edges: np.ndarray, dw: int, dh: int
) -> list[np.ndarray]:
    """Oriented Hough line pairs (near-horizontal x near-vertical), like CAP-2."""
    raw = cv2.HoughLines(edges, 1.0, np.pi / 180.0, max(35, int(min(dw, dh) * 0.18)))
    if raw is None:
        return []
    horiz: list[tuple[float, float]] = []
    vert: list[tuple[float, float]] = []
    deg25 = float(np.deg2rad(25.0))
    for item in raw[:, 0]:
        rho, theta = float(item[0]), float(item[1])
        # theta near pi/2 = horizontal line; near 0 or pi = vertical line
        if abs(theta - np.pi / 2.0) <= deg25:
            horiz.append((rho, theta))
        elif theta <= deg25 or abs(theta - np.pi) <= deg25:
            if theta > np.pi / 2.0:
                rho, theta = -rho, theta - float(np.pi)
            vert.append((rho, theta))
    horiz = _dedup_lines(horiz)
    vert = _dedup_lines(vert)
    quads: list[np.ndarray] = []
    for i in range(len(horiz)):
        for j in range(i + 1, len(horiz)):
            for k in range(len(vert)):
                for m in range(k + 1, len(vert)):
                    p1 = _intersect_polar(*horiz[i], *vert[k])
                    p2 = _intersect_polar(*horiz[i], *vert[m])
                    p3 = _intersect_polar(*horiz[j], *vert[m])
                    p4 = _intersect_polar(*horiz[j], *vert[k])
                    if p1 is None or p2 is None or p3 is None or p4 is None:
                        continue
                    quads.append(_order_quad(np.array([p1, p2, p3, p4])))
    return quads


def _find_inner_quad(rgb: np.ndarray) -> tuple[Quad | None, float, bool]:
    """Detect an ID-1 card quad inside an uncropped frame.

    Returns (quad_in_orig_coords | None, area_ratio, clipped).
    """
    orig_h, orig_w = rgb.shape[:2]
    scale = max(orig_w, orig_h) / float(DETECT_MAX_SIDE)
    if scale > 1.0:
        dw = max(1, int(round(orig_w / scale)))
        dh = max(1, int(round(orig_h / scale)))
        small = cv2.resize(rgb, (dw, dh), interpolation=cv2.INTER_AREA)
    else:
        scale = 1.0
        dw, dh = orig_w, orig_h
        small = rgb

    gray_u8 = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY)
    gray = gray_u8.astype(np.float32)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)
    blur = cv2.GaussianBlur(gray_u8, (5, 5), 0)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)
    edge_thr = max(30.0, float(np.percentile(mag, 85)))

    frame_area = float(dw * dh)
    min_area = 0.08 * frame_area
    max_area = 0.94 * frame_area

    candidates: list[np.ndarray] = []

    # Strategy 1: multi-threshold Canny + morphological close + oriented Hough line quads
    med = float(np.median(blur))
    for lo_f, hi_f, ksz in ((0.4, 1.2, 5), (0.2, 0.8, 7), (0.15, 0.5, 9)):
        lo = max(8.0, lo_f * med)
        hi = max(lo + 18.0, min(250.0, hi_f * med))
        edges = cv2.Canny(blur, lo, hi)
        if ksz in (5, 7):
            candidates.extend(_quad_candidates_from_hough(edges, dw, dh))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (ksz, ksz))
        closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, kernel)
        candidates.extend(_quad_candidates_from_contours(closed, min_area, max_area))

    # Strategy 2: Lab color distance from outer frame border (card on textured/colored table)
    ring = max(4, int(round(0.04 * min(dw, dh))))
    border_pixels = np.concatenate(
        [
            lab[:ring, :, :].reshape(-1, 3),
            lab[-ring:, :, :].reshape(-1, 3),
            lab[:, :ring, :].reshape(-1, 3),
            lab[:, -ring:, :].reshape(-1, 3),
        ],
        axis=0,
    )
    bg_med = np.median(border_pixels, axis=0)
    dist_map = np.linalg.norm(lab - bg_med, axis=2)
    dist_u8 = np.clip(
        dist_map * (255.0 / max(1.0, float(dist_map.max()))), 0, 255
    ).astype(np.uint8)
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    for thr_mode in (
        cv2.threshold(dist_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1],
        (
            dist_map > max(12.0, float(np.percentile(dist_map[:ring, :], 90)) * 1.4)
        ).astype(np.uint8)
        * 255,
    ):
        fg_clean = cv2.morphologyEx(thr_mode, cv2.MORPH_CLOSE, kernel)
        fg_clean = cv2.morphologyEx(fg_clean, cv2.MORPH_OPEN, kernel)
        candidates.extend(_quad_candidates_from_contours(fg_clean, min_area, max_area))

    # Strategy 3: Otsu luminance foreground (both polarities)
    _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    for mask in (otsu, cv2.bitwise_not(otsu)):
        cleaned = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        candidates.extend(_quad_candidates_from_contours(cleaned, min_area, max_area))

    full_aspect = max(orig_w, orig_h) / max(1.0, float(min(orig_w, orig_h)))
    frame_is_id1 = 1.45 <= full_aspect <= 1.72
    margin = 0.05 * max(dw, dh)

    best_score = 0.0
    best_quad: np.ndarray | None = None
    best_area_ratio = 1.0

    for q in candidates:
        if not _well_shaped(q):
            continue
        if (
            np.any(q[:, 0] < -margin)
            or np.any(q[:, 1] < -margin)
            or np.any(q[:, 0] > dw + margin)
            or np.any(q[:, 1] > dh + margin)
        ):
            continue
        area = _polygon_area(q)
        area_ratio = area / frame_area
        if area_ratio < (0.18 if frame_is_id1 else 0.08) or area_ratio > 0.94:
            continue

        top_len = float(np.linalg.norm(q[1] - q[0]))
        bot_len = float(np.linalg.norm(q[2] - q[3]))
        left_len = float(np.linalg.norm(q[3] - q[0]))
        right_len = float(np.linalg.norm(q[2] - q[1]))
        horiz = 0.5 * (top_len + bot_len)
        vert = 0.5 * (left_len + right_len)
        long_side, short_side = max(horiz, vert), max(1e-3, min(horiz, vert))
        aspect = long_side / short_side
        aspect_dev = abs(aspect - ID1_ASPECT) / ID1_ASPECT
        if aspect_dev > 0.13:
            continue

        supports: list[float] = []
        lumas: list[float] = []
        labs: list[float] = []
        for idx in range(4):
            sup, lc, labc = _side_support_and_contrast(
                gx, gy, mag, gray, lab, edge_thr, q[idx], q[(idx + 1) % 4]
            )
            supports.append(sup)
            lumas.append(lc)
            labs.append(labc)

        s_sorted = sorted(supports)
        min_req = 0.45 if frame_is_id1 else 0.30
        sec_req = 0.60 if frame_is_id1 else 0.50
        mean_sup = float(np.mean(supports))
        if s_sorted[0] < min_req or s_sorted[1] < sec_req:
            continue
        if frame_is_id1 and mean_sup < 0.68:
            continue

        # Consistent boundary contrast: card stands out from background on >= 3 sides
        luma_sign = float(np.sign(sum(lumas)))
        luma_consistent = (
            luma_sign != 0.0
            and not any(np.sign(c) == -luma_sign and abs(c) > 8.0 for c in lumas)
            and sum(abs(c) >= 12.0 for c in lumas) >= 3
        )
        lab_consistent = sum(c >= 10.0 for c in labs) >= 3
        if not (luma_consistent or lab_consistent):
            continue

        score = mean_sup * (1.0 - 0.6 * aspect_dev / 0.13) * (0.55 + 0.45 * area_ratio)
        if score > best_score:
            best_score = score
            best_quad = q
            best_area_ratio = area_ratio

    if best_quad is None:
        return None, 1.0, False

    scaled = best_quad * scale
    # Orient so top edge (0->1) is a long edge if card is portrait-tilted
    top_w = float(np.linalg.norm(scaled[1] - scaled[0]))
    left_h = float(np.linalg.norm(scaled[3] - scaled[0]))
    if left_h > top_w * 1.15:
        scaled = np.roll(scaled, -1, axis=0)
    clipped = bool(
        np.any(scaled[:, 0] < -2.0)
        or np.any(scaled[:, 1] < -2.0)
        or np.any(scaled[:, 0] > orig_w + 2.0)
        or np.any(scaled[:, 1] > orig_h + 2.0)
    )
    # Inset corners ~0.5% toward centroid so background border pixels never bleed
    # into straightened card edges (prevents false recapture bezels in FRG-1)
    centroid = scaled.mean(axis=0)
    scaled = centroid + (scaled - centroid) * 0.992
    quad_tuple: Quad = tuple((float(x), float(y)) for x, y in scaled)
    return quad_tuple, best_area_ratio, clipped


def card_likeness(rgb: np.ndarray) -> tuple[bool, float, float]:
    """Return (is_card_like, spatial_autocorr, textured_tile_share).

    Rejects random noise (near-zero spatial autocorrelation) and blank/uniform
    images (near-zero luminance variance or textured tile share).
    """
    h, w = rgb.shape[:2]
    scale = max(w, h) / 320.0
    if scale > 1.0:
        small = cv2.resize(
            rgb,
            (max(8, int(round(w / scale))), max(8, int(round(h / scale)))),
            interpolation=cv2.INTER_AREA,
        )
    else:
        small = rgb
    gray = cv2.cvtColor(small, cv2.COLOR_RGB2GRAY).astype(np.float32)
    std = float(gray.std())
    if std < 8.0:
        return False, 1.0, 0.0

    # Lag-1 horizontal and vertical spatial correlation
    def _corr(a: np.ndarray, b: np.ndarray) -> float:
        a0 = a - a.mean()
        b0 = b - b.mean()
        denom = float(np.sqrt(np.sum(a0 * a0) * np.sum(b0 * b0)))
        return float(np.sum(a0 * b0) / denom) if denom > 1e-6 else 0.0

    r_h = _corr(gray[:, :-1], gray[:, 1:])
    r_v = _corr(gray[:-1, :], gray[1:, :])
    spatial_corr = max(r_h, r_v)

    gx = cv2.Sobel(gray, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray, cv2.CV_32F, 0, 1, ksize=3)
    mag = cv2.magnitude(gx, gy)

    tile = 8
    sh, sw = gray.shape
    rows, cols = sh // tile, sw // tile
    if rows == 0 or cols == 0:
        return False, spatial_corr, 0.0
    blocks = mag[: rows * tile, : cols * tile].reshape(rows, tile, cols, tile)
    tile_means = blocks.mean(axis=(1, 3))
    texture_ratio = float(np.mean(tile_means > 18.0))

    # Random noise: spatial_corr ~ 0.0; blank/solid: texture_ratio ~ 0.0
    is_like = spatial_corr >= 0.45 and texture_ratio >= 0.05
    return is_like, spatial_corr, texture_ratio


def detect_card(img: Image.Image) -> CardDetection:
    """Locate an ID-1 card in `img` and assess its geometry and card-likeness."""
    rgb = np.asarray(img.convert("RGB"))
    orig_h, orig_w = rgb.shape[:2]

    quad, area_ratio, clipped = _find_inner_quad(rgb)
    if quad is not None:
        pts = np.asarray(quad, dtype=np.float64)
        top_len = float(np.linalg.norm(pts[1] - pts[0]))
        bot_len = float(np.linalg.norm(pts[2] - pts[3]))
        left_len = float(np.linalg.norm(pts[3] - pts[0]))
        right_len = float(np.linalg.norm(pts[2] - pts[1]))
        horiz = 0.5 * (top_len + bot_len)
        vert = 0.5 * (left_len + right_len)
        card_w, card_h = max(horiz, vert), min(horiz, vert)
        is_full_frame = False
        # Evaluate card-likeness inside the bounding box of the detected quad
        x0 = max(0, int(np.floor(pts[:, 0].min())))
        y0 = max(0, int(np.floor(pts[:, 1].min())))
        x1 = min(orig_w, int(np.ceil(pts[:, 0].max())))
        y1 = min(orig_h, int(np.ceil(pts[:, 1].max())))
        roi = rgb[y0:y1, x0:x1] if x1 > x0 + 8 and y1 > y0 + 8 else rgb
    else:
        card_w = float(max(orig_w, orig_h))
        card_h = float(min(orig_w, orig_h))
        is_full_frame = True
        roi = rgb

    is_like, spatial_corr, texture_ratio = card_likeness(roi)
    aspect_ratio = card_w / max(1.0, card_h)
    return CardDetection(
        quad=quad,
        is_full_frame=is_full_frame,
        card_width=card_w,
        card_height=card_h,
        area_ratio=area_ratio,
        aspect_ratio=aspect_ratio,
        is_card_like=is_like,
        clipped=clipped,
        spatial_corr=spatial_corr,
        texture_ratio=texture_ratio,
    )
