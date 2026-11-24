"""Card boundary detection and card-likeness checks shared by #1, #2, and #4.

Under D-033, the browser uploads the full uncropped camera frame, whereas synthetic
cards and some benchmark images are already tightly cropped to the card itself.
`detect_card` locates an ID-1 card quadrilateral (85.6 x 54 mm, aspect ~1.585)
inside uncropped frames using an early-exit cascade (fast contour/Lab segmentation
first, Otsu second, oriented Hough lines last) with vectorized side-support scoring,
and distinguishes real/synthetic cards from blank frames, random noise, and severely
cropped fragments.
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
_TS = np.linspace(SIDE_END_SKIP, 1.0 - SIDE_END_SKIP, SIDE_SAMPLES, dtype=np.float32)
_OFFSETS = np.array([0, -1, 1, -2, 2, -3, 3], dtype=np.float32)
_COS_NORMAL_MIN = float(np.cos(np.deg2rad(25.0)))
_STAGE1_EARLY_EXIT = 0.72
_STAGE2_EARLY_EXIT = 0.65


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
    start = int(np.argmin(ordered[:, 0] + ordered[:, 1]))
    rolled = np.roll(ordered, -start, axis=0)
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
    prev_pts = np.roll(quad, 1, axis=0)
    next_pts = np.roll(quad, -1, axis=0)
    a = prev_pts - quad
    b = next_pts - quad
    na = np.hypot(a[:, 0], a[:, 1])
    nb = np.hypot(b[:, 0], b[:, 1])
    if bool(np.any(na < 1e-3) or np.any(nb < 1e-3)):
        return False
    cross = a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]
    if bool(np.any(cross == 0.0)):
        return False
    if not (bool(np.all(cross > 0.0)) or bool(np.all(cross < 0.0))):
        return False
    cos_ang = np.clip((a[:, 0] * b[:, 0] + a[:, 1] * b[:, 1]) / (na * nb), -1.0, 1.0)
    # Interior angles in [60, 120] degrees <=> |cos(angle)| <= 0.5
    return bool(np.all(np.abs(cos_ang) <= 0.5))


def _sides_support_and_contrast_vec(
    gx: np.ndarray,
    gy: np.ndarray,
    mag: np.ndarray,
    gray: np.ndarray,
    lab: np.ndarray,
    edge_thr: float,
    quad: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized support, signed luminance contrast, and Lab delta for all 4 sides."""
    h, w = gray.shape
    a = quad.astype(np.float32)  # (4, 2)
    b = np.roll(a, -1, axis=0)  # (4, 2)
    vec = b - a  # (4, 2)
    lengths = np.hypot(vec[:, 0], vec[:, 1])  # (4,)
    if bool(np.any(lengths < 1e-3)):
        z = np.zeros(4, dtype=np.float32)
        return z, z, z

    # Inward normal for clockwise (TL, TR, BR, BL) in y-down image coords
    nx = (-vec[:, 1] / lengths)[:, None]  # (4, 1)
    ny = (vec[:, 0] / lengths)[:, None]  # (4, 1)

    # Sample points along each side: (4, S)
    px = a[:, 0:1] + vec[:, 0:1] * _TS[None, :]
    py = a[:, 1:2] + vec[:, 1:2] * _TS[None, :]

    # Probe normal offsets: (4, S, O)
    xs = np.rint(px[:, :, None] + nx[:, :, None] * _OFFSETS[None, None, :]).astype(
        np.int32
    )
    ys = np.rint(py[:, :, None] + ny[:, :, None] * _OFFSETS[None, None, :]).astype(
        np.int32
    )
    valid = (xs >= 1) & (xs < w - 1) & (ys >= 1) & (ys < h - 1)
    xs_c = np.clip(xs, 1, max(1, w - 2))
    ys_c = np.clip(ys, 1, max(1, h - 2))

    m_val = mag[ys_c, xs_c]
    strong = valid & (m_val > edge_thr)
    gx_v = gx[ys_c, xs_c]
    gy_v = gy[ys_c, xs_c]
    gl = np.hypot(gx_v, gy_v) + 1e-6
    cos_v = np.abs((gx_v * nx[:, :, None] + gy_v * ny[:, :, None]) / gl)
    matched = np.any(strong & (cos_v >= _COS_NORMAL_MIN), axis=2)  # (4, S)
    supports = matched.mean(axis=1).astype(np.float32)

    # Inward vs outward contrast at +/- 4 px
    ix = np.rint(px + nx * 4.0).astype(np.int32)
    iy = np.rint(py + ny * 4.0).astype(np.int32)
    ox = np.rint(px - nx * 4.0).astype(np.int32)
    oy = np.rint(py - ny * 4.0).astype(np.int32)
    c_valid = (
        (ix >= 0)
        & (ix < w)
        & (iy >= 0)
        & (iy < h)
        & (ox >= 0)
        & (ox < w)
        & (oy >= 0)
        & (oy < h)
    )
    ix_c = np.clip(ix, 0, w - 1)
    iy_c = np.clip(iy, 0, h - 1)
    ox_c = np.clip(ox, 0, w - 1)
    oy_c = np.clip(oy, 0, h - 1)

    counts = np.maximum(1, c_valid.sum(axis=1)).astype(np.float32)
    luma_diff = np.where(c_valid, gray[iy_c, ix_c] - gray[oy_c, ox_c], 0.0)
    luma_c = (luma_diff.sum(axis=1) / counts).astype(np.float32)

    lab_delta = np.linalg.norm(lab[iy_c, ix_c] - lab[oy_c, ox_c], axis=2)
    lab_c = (np.where(c_valid, lab_delta, 0.0).sum(axis=1) / counts).astype(np.float32)
    return supports, luma_c, lab_c


def _quad_candidates_from_contours(
    binary: np.ndarray, min_area: float, max_area: float
) -> list[np.ndarray]:
    contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    contours = sorted(contours, key=cv2.contourArea, reverse=True)[:12]
    quads: list[np.ndarray] = []
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < min_area or area > max_area:
            continue
        hull = cv2.convexHull(cnt)
        hull_peri = cv2.arcLength(hull, True)
        if hull_peri < 1.0:
            continue
        for eps in (0.02, 0.04):
            approx = cv2.approxPolyDP(hull, eps * hull_peri, True)
            if len(approx) == 4:
                quads.append(_order_quad(approx.reshape(4, 2)))
                break
        rect = cv2.minAreaRect(hull)
        quads.append(_order_quad(cv2.boxPoints(rect)))
    return quads


def _dedup_lines(
    lines: list[tuple[float, float]],
    rho_tol: float = 10.0,
    theta_tol: float = 0.10,
    limit: int = 6,
) -> list[tuple[float, float]]:
    kept: list[tuple[float, float]] = []
    for rho, theta in lines:
        if all(
            abs(rho - kr) > rho_tol or abs(theta - kt) > theta_tol for kr, kt in kept
        ):
            kept.append((rho, theta))
        if len(kept) >= limit:
            break
    return kept


def _quad_candidates_from_hough(
    edges: np.ndarray, dw: int, dh: int, min_area: float, max_area: float
) -> list[np.ndarray]:
    """Oriented Hough line pairs (near-horizontal x near-vertical), pre-filtered."""
    raw = cv2.HoughLines(edges, 1.0, np.pi / 180.0, max(35, int(min(dw, dh) * 0.18)))
    if raw is None:
        return []
    horiz: list[tuple[float, float]] = []
    vert: list[tuple[float, float]] = []
    deg25 = float(np.deg2rad(25.0))
    for item in raw[:, 0]:
        rho, theta = float(item[0]), float(item[1])
        if abs(theta - np.pi / 2.0) <= deg25:
            horiz.append((rho, theta))
        elif theta <= deg25 or abs(theta - np.pi) <= deg25:
            if theta > np.pi / 2.0:
                rho, theta = -rho, theta - float(np.pi)
            vert.append((rho, theta))
    horiz = _dedup_lines(horiz, limit=6)
    vert = _dedup_lines(vert, limit=6)
    if len(horiz) < 2 or len(vert) < 2:
        return []

    # Precompute all H x V intersections once
    h_arr = np.array(horiz, dtype=np.float64)
    v_arr = np.array(vert, dtype=np.float64)
    ch, sh = np.cos(h_arr[:, 1])[:, None], np.sin(h_arr[:, 1])[:, None]
    cv_a, sv_a = np.cos(v_arr[:, 1])[None, :], np.sin(v_arr[:, 1])[None, :]
    det = ch * sv_a - sh * cv_a
    valid_det = np.abs(det) >= 1e-4
    safe_det = np.where(valid_det, det, 1.0)
    ix = (h_arr[:, 0:1] * sv_a - v_arr[:, 0][None, :] * sh) / safe_det
    iy = (v_arr[:, 0][None, :] * ch - h_arr[:, 0:1] * cv_a) / safe_det

    margin = 0.05 * max(dw, dh)
    quads: list[np.ndarray] = []
    nh, nv = len(horiz), len(vert)
    for i in range(nh):
        for j in range(i + 1, nh):
            for k in range(nv):
                for m in range(k + 1, nv):
                    if not (
                        valid_det[i, k]
                        and valid_det[i, m]
                        and valid_det[j, m]
                        and valid_det[j, k]
                    ):
                        continue
                    xs = (ix[i, k], ix[i, m], ix[j, m], ix[j, k])
                    ys = (iy[i, k], iy[i, m], iy[j, m], iy[j, k])
                    min_x, max_x = min(xs), max(xs)
                    min_y, max_y = min(ys), max(ys)
                    if (
                        min_x < -margin
                        or min_y < -margin
                        or max_x > dw + margin
                        or max_y > dh + margin
                    ):
                        continue
                    pts = np.array(
                        [
                            [xs[0], ys[0]],
                            [xs[1], ys[1]],
                            [xs[2], ys[2]],
                            [xs[3], ys[3]],
                        ],
                        dtype=np.float64,
                    )
                    # The quad's own area and side ratio: a turned card's bounding box
                    # is squarer and larger than the card, so it would be dropped here.
                    est_area = _polygon_area(pts)
                    if est_area < min_area or est_area > max_area * 1.15:
                        continue
                    sides = np.hypot(*(np.roll(pts, -1, axis=0) - pts).T)
                    pair_a, pair_b = sides[0] + sides[2], sides[1] + sides[3]
                    long_s, short_s = (
                        max(pair_a, pair_b),
                        max(1e-3, min(pair_a, pair_b)),
                    )
                    if abs(long_s / short_s - ID1_ASPECT) / ID1_ASPECT > 0.16:
                        continue
                    quads.append(_order_quad(pts))
    return quads


def _score_candidates(
    candidates: list[np.ndarray],
    *,
    gx: np.ndarray,
    gy: np.ndarray,
    mag: np.ndarray,
    gray: np.ndarray,
    lab: np.ndarray,
    edge_thr: float,
    dw: int,
    dh: int,
    frame_is_id1: bool,
    best_score: float,
    best_quad: np.ndarray | None,
    best_area_ratio: float,
) -> tuple[float, np.ndarray | None, float]:
    frame_area = float(dw * dh)
    margin = 0.05 * max(dw, dh)
    min_ratio = 0.18 if frame_is_id1 else 0.08
    min_req = 0.45 if frame_is_id1 else 0.30
    sec_req = 0.60 if frame_is_id1 else 0.50

    seen_keys: set[tuple[int, ...]] = set()
    for q in candidates:
        # Quantized dedup (2 px grid) skips identical quads across strategies
        key = tuple(int(v) for v in np.rint(q.reshape(-1) * 0.5))
        if key in seen_keys:
            continue
        seen_keys.add(key)

        if (
            np.any(q[:, 0] < -margin)
            or np.any(q[:, 1] < -margin)
            or np.any(q[:, 0] > dw + margin)
            or np.any(q[:, 1] > dh + margin)
        ):
            continue
        if not _well_shaped(q):
            continue
        area = _polygon_area(q)
        area_ratio = area / frame_area
        if area_ratio < min_ratio or area_ratio > 0.94:
            continue

        top_len = float(np.hypot(q[1, 0] - q[0, 0], q[1, 1] - q[0, 1]))
        bot_len = float(np.hypot(q[2, 0] - q[3, 0], q[2, 1] - q[3, 1]))
        left_len = float(np.hypot(q[3, 0] - q[0, 0], q[3, 1] - q[0, 1]))
        right_len = float(np.hypot(q[2, 0] - q[1, 0], q[2, 1] - q[1, 1]))
        horiz = 0.5 * (top_len + bot_len)
        vert = 0.5 * (left_len + right_len)
        long_side, short_side = max(horiz, vert), max(1e-3, min(horiz, vert))
        aspect_dev = abs(long_side / short_side - ID1_ASPECT) / ID1_ASPECT
        if aspect_dev > 0.13:
            continue

        supports, lumas, labs = _sides_support_and_contrast_vec(
            gx, gy, mag, gray, lab, edge_thr, q
        )
        s_sorted = np.sort(supports)
        mean_sup = float(supports.mean())
        if float(s_sorted[0]) < min_req or float(s_sorted[1]) < sec_req:
            continue
        if frame_is_id1 and mean_sup < 0.68:
            continue

        luma_sum = float(lumas.sum())
        luma_sign = float(np.sign(luma_sum))
        luma_consistent = (
            luma_sign != 0.0
            and not bool(np.any((np.sign(lumas) == -luma_sign) & (np.abs(lumas) > 8.0)))
            and int(np.sum(np.abs(lumas) >= 12.0)) >= 3
        )
        lab_consistent = int(np.sum(labs >= 10.0)) >= 3
        if not (luma_consistent or lab_consistent):
            continue

        score = mean_sup * (1.0 - 0.6 * aspect_dev / 0.13) * (0.55 + 0.45 * area_ratio)
        if score > best_score:
            best_score = score
            best_quad = q
            best_area_ratio = area_ratio

    return best_score, best_quad, best_area_ratio


def _find_inner_quad(
    small: np.ndarray, orig_w: int, orig_h: int, scale: float
) -> tuple[Quad | None, float, bool]:
    """Detect an ID-1 card quad via an early-exit 3-stage cascade."""
    dh, dw = small.shape[:2]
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
    full_aspect = max(orig_w, orig_h) / max(1.0, float(min(orig_w, orig_h)))
    frame_is_id1 = 1.45 <= full_aspect <= 1.72

    best_score, best_quad, best_area_ratio = 0.0, None, 1.0

    def _eval(cands: list[np.ndarray]) -> None:
        nonlocal best_score, best_quad, best_area_ratio
        best_score, best_quad, best_area_ratio = _score_candidates(
            cands,
            gx=gx,
            gy=gy,
            mag=mag,
            gray=gray,
            lab=lab,
            edge_thr=edge_thr,
            dw=dw,
            dh=dh,
            frame_is_id1=frame_is_id1,
            best_score=best_score,
            best_quad=best_quad,
            best_area_ratio=best_area_ratio,
        )

    # Stage 1 (fast path): primary Canny contours + Lab border-distance Otsu contours
    med = float(np.median(blur))
    lo1 = max(8.0, 0.35 * med)
    hi1 = max(lo1 + 18.0, min(250.0, 1.1 * med))
    edges1 = cv2.Canny(blur, lo1, hi1)
    k5 = cv2.getStructuringElement(cv2.MORPH_RECT, (5, 5))
    stage1 = _quad_candidates_from_contours(
        cv2.morphologyEx(edges1, cv2.MORPH_CLOSE, k5), min_area, max_area
    )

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
    k7 = cv2.getStructuringElement(cv2.MORPH_RECT, (7, 7))
    _, fg_otsu = cv2.threshold(dist_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    fg_clean = cv2.morphologyEx(
        cv2.morphologyEx(fg_otsu, cv2.MORPH_CLOSE, k7), cv2.MORPH_OPEN, k7
    )
    stage1.extend(_quad_candidates_from_contours(fg_clean, min_area, max_area))
    _eval(stage1)

    # Stage 2 (fallback): Otsu luminance + softer Canny + Lab border-percentile mask
    edges2: np.ndarray | None = None
    if best_score < _STAGE1_EARLY_EXIT:
        stage2: list[np.ndarray] = []
        lo2 = max(8.0, 0.2 * med)
        hi2 = max(lo2 + 18.0, min(250.0, 0.75 * med))
        edges2 = cv2.Canny(blur, lo2, hi2)
        stage2.extend(
            _quad_candidates_from_contours(
                cv2.morphologyEx(edges2, cv2.MORPH_CLOSE, k7), min_area, max_area
            )
        )
        fg_pct = (
            dist_map > max(12.0, float(np.percentile(dist_map[:ring, :], 90)) * 1.4)
        ).astype(np.uint8) * 255
        stage2.extend(
            _quad_candidates_from_contours(
                cv2.morphologyEx(
                    cv2.morphologyEx(fg_pct, cv2.MORPH_CLOSE, k7), cv2.MORPH_OPEN, k7
                ),
                min_area,
                max_area,
            )
        )
        _, otsu = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        for mask in (otsu, cv2.bitwise_not(otsu)):
            stage2.extend(
                _quad_candidates_from_contours(
                    cv2.morphologyEx(mask, cv2.MORPH_CLOSE, k7), min_area, max_area
                )
            )
        _eval(stage2)

    # Stage 3 (Hough line fallback): only when contour strategies didn't find a strong quad
    if best_score < _STAGE2_EARLY_EXIT:
        hough_edges = edges2 if edges2 is not None else edges1
        stage3 = _quad_candidates_from_hough(hough_edges, dw, dh, min_area, max_area)
        _eval(stage3)

    if best_quad is None:
        return None, 1.0, False

    scaled = best_quad * scale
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
    # Inset corners ~0.4% toward centroid so background border pixels never bleed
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

    is_like = spatial_corr >= 0.45 and texture_ratio >= 0.05
    return is_like, spatial_corr, texture_ratio


def detect_card(img: Image.Image) -> CardDetection:
    """Locate an ID-1 card in `img` and assess its geometry and card-likeness."""
    rgb_img = img.convert("RGB")
    orig_w, orig_h = rgb_img.size
    scale = max(orig_w, orig_h) / float(DETECT_MAX_SIDE)
    if scale > 1.0:
        dw = max(1, int(round(orig_w / scale)))
        dh = max(1, int(round(orig_h / scale)))
        small = np.asarray(
            rgb_img.resize((dw, dh), Image.Resampling.BILINEAR, reducing_gap=3.0),
            dtype=np.uint8,
        )
    else:
        scale = 1.0
        dw, dh = orig_w, orig_h
        small = np.asarray(rgb_img, dtype=np.uint8)

    # Fast early reject for completely blank frames or pure random noise
    global_like, global_corr, global_tex = card_likeness(small)
    if not global_like:
        card_w = float(max(orig_w, orig_h))
        card_h = float(min(orig_w, orig_h))
        return CardDetection(
            quad=None,
            is_full_frame=True,
            card_width=card_w,
            card_height=card_h,
            area_ratio=1.0,
            aspect_ratio=card_w / max(1.0, card_h),
            is_card_like=False,
            clipped=False,
            spatial_corr=global_corr,
            texture_ratio=global_tex,
        )

    quad, area_ratio, clipped = _find_inner_quad(small, orig_w, orig_h, scale)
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
        # Evaluate card-likeness inside the detected quad on the already-downscaled buffer
        s_pts = pts / scale
        x0 = max(0, int(np.floor(s_pts[:, 0].min())))
        y0 = max(0, int(np.floor(s_pts[:, 1].min())))
        x1 = min(dw, int(np.ceil(s_pts[:, 0].max())))
        y1 = min(dh, int(np.ceil(s_pts[:, 1].max())))
        roi = small[y0:y1, x0:x1] if x1 > x0 + 8 and y1 > y0 + 8 else small
        is_like, spatial_corr, texture_ratio = card_likeness(roi)
    else:
        card_w = float(max(orig_w, orig_h))
        card_h = float(min(orig_w, orig_h))
        is_full_frame = True
        is_like, spatial_corr, texture_ratio = global_like, global_corr, global_tex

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
