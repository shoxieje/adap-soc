"""Simulated CCCD recaptures for #4 (FRG-1), in place of the team's photos (data.md §5.1).

    uv run --directory backend --group train python ../data/sim_recaptures.py

The team's photos of the recapture kit cannot be shared, so this renders the same plan
(data/generated/recapture-kit/plan.csv: 200 cards, one print and one screen medium each, a
frontal and a tilted shot per medium) as simulated phone photos. The medium is rendered at a
finer scale than the camera sees it, then photographed by resampling, so the artifacts come from
the medium's own structure, as they do in a real photo:

- print_color, print_gray: office paper. Halftone dots (CMYK screens at 15/75/0/45 degrees, or
  one black screen), gamut loss, a raised black, paper grain.
- print_photo: glossy photo paper. Continuous tone, higher contrast, a specular highlight.
- print_cutout: a colour print cut to the card's edge, laid on a mat: halftone, a thin white
  rim, a drop shadow.
- screen_phone, screen_monitor: an LCD. Each screen pixel is three RGB stripes with a black
  matrix between them. The camera's grid samples that pattern without a prefilter, so moiré
  appears where the two grids beat. Backlight white point, gamma, a glare patch.

Then the camera: perspective (frontal, or tilted 15-30 degrees), a background, light falloff,
defocus, sensor noise, JPEG 80-95. The quad (TL, TR, BR, BL) is where the card's corners landed.

A simulation, not a photo: a model may learn the simulator. DLC's real recaptures stay the check
that it learned recapture. Writes data/generated/forgery-recapture/<medium>/*.jpg and index.csv in
the format of data/ingest_recaptures.py (phone `simulated`), which build_forgery_split.py reads.
Deterministic: one seeded generator per card and medium.
"""

import csv
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np

DATA = Path(__file__).resolve().parent
PLAN = DATA / "generated" / "recapture-kit" / "plan.csv"
OUT = DATA / "generated" / "forgery-recapture"
SEED = "sim-recapture-v1"
PHOTO = (1600, 1200)  # camera frame, landscape
FIELDS = ["path", "card", "identity", "split", "label", "attack_type", "content", "phone", "quad"]


def _rng(*key: str) -> np.random.Generator:
    return np.random.default_rng(int.from_bytes(hashlib.sha256(":".join((SEED, *key)).encode()).digest()[:8]))


def _halftone(gray: np.ndarray, angle: float, cell: float) -> np.ndarray:
    """Amplitude-modulated dots: 1 = ink, 0 = paper. `gray` is ink coverage in [0, 1]."""
    h, w = gray.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    a = np.deg2rad(angle)
    u = (xx * np.cos(a) + yy * np.sin(a)) / cell
    v = (-xx * np.sin(a) + yy * np.cos(a)) / cell
    # distance to the nearest dot centre, 0 at the centre and ~0.707 at the cell corner
    d = np.hypot(u - np.round(u), v - np.round(v))
    radius = np.sqrt(np.clip(gray, 0, 1) / np.pi)  # dot area = coverage
    return (d < radius).astype(np.float32)


def _paper(shape: tuple[int, int], rng: np.random.Generator) -> np.ndarray:
    grain = cv2.GaussianBlur(rng.normal(0, 1, shape).astype(np.float32), (0, 0), 1.2)
    return 1.0 - 0.02 * np.abs(grain)


def render_print(card: np.ndarray, medium: str, rng: np.random.Generator) -> np.ndarray:
    """The printed card as seen at 4x the card file's resolution, float RGB in [0, 1]."""
    big = cv2.resize(card, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255
    if medium == "print_photo":
        out = np.clip((big - 0.5) * rng.uniform(1.05, 1.2) + 0.5, 0, 1)
        return out * rng.uniform(0.93, 0.98) + 0.01
    cell = rng.uniform(4.0, 6.0)  # ~150 lpi on a card 85.6 mm wide
    paper = _paper(big.shape[:2], rng)
    tint = np.array([1.0, rng.uniform(0.985, 1.0), rng.uniform(0.95, 0.99)], np.float32)
    if medium == "print_gray":
        k = 1 - big @ np.array([0.299, 0.587, 0.114], np.float32)
        ink = _halftone(k, 45, cell)
        out = (1 - ink * rng.uniform(0.82, 0.9))[..., None] * np.ones(3, np.float32)
    else:
        c, m, y = 1 - big[..., 0], 1 - big[..., 1], 1 - big[..., 2]
        k = np.minimum(np.minimum(c, m), y)
        inks = {}
        for name, plate, angle in (("c", c - k, 15), ("m", m - k, 75), ("y", y - k, 0), ("k", k, 45)):
            inks[name] = _halftone(plate / np.maximum(1 - k, 1e-3) if name != "k" else plate, angle, cell)
        cov = np.stack([inks["c"], inks["m"], inks["y"]], -1) * 0.88
        out = (1 - cov) * (1 - inks["k"][..., None] * 0.85)
        # an office printer's gamut: duller colours
        g = out.mean(-1, keepdims=True)
        out = g + (out - g) * rng.uniform(0.75, 0.9)
    out = cv2.GaussianBlur(out, (0, 0), 0.6)  # ink spread
    out = out * paper[..., None] * tint
    if medium == "print_cutout":
        rim = max(2, int(rng.uniform(2, 6)))
        out = cv2.copyMakeBorder(out, rim, rim, rim, rim, cv2.BORDER_CONSTANT, value=(0.97, 0.97, 0.95))
    return np.clip(out, 0, 1)


SCREEN_MARGIN = 0.08  # white around the card on the screen, a share of the card's width


def render_screen(card: np.ndarray, medium: str, brightness: str,
                  rng: np.random.Generator) -> tuple[np.ndarray, tuple[int, int, int, int]]:
    """The card on an LCD, at 3 sample points per screen pixel, float RGB in [0, 1], and the
    card's box in it."""
    cw = int(rng.uniform(560, 760) if medium == "screen_phone" else rng.uniform(1000, 1400))
    chh = round(card.shape[0] * cw / card.shape[1])
    m = round(SCREEN_MARGIN * cw)
    px = cv2.resize(card, (cw, chh), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    px = cv2.copyMakeBorder(px, m, m, m, m, cv2.BORDER_CONSTANT, value=(1.0, 1.0, 1.0))
    h, width = px.shape[:2]
    px = px ** rng.uniform(0.9, 1.1)  # panel gamma
    sub = np.repeat(np.repeat(px, 3, axis=0), 3, axis=1)
    stripe = np.zeros((3, 3, 3), np.float32)
    for ch in range(3):
        stripe[0:2, ch, ch] = 1.0  # one subpixel column per channel; the third row is the matrix
    sub *= np.tile(stripe, (h, width, 1)) * 4.5  # lit area is 2/9 of each channel
    white = np.array([rng.uniform(0.9, 0.97), rng.uniform(0.95, 1.0), 1.0], np.float32)
    level = rng.uniform(0.85, 1.0) if brightness == "high" else rng.uniform(0.45, 0.65)
    box = (3 * m, 3 * m, 3 * (m + cw) - 1, 3 * (m + chh) - 1)
    return sub * white * level, box  # not clipped: the lens averages the stripes first


def _quad(w: int, h: int, tilted: bool, rng: np.random.Generator) -> np.ndarray:
    """Where the medium's corners land in the photo."""
    fill = rng.uniform(0.6, 0.8)
    cw = PHOTO[0] * fill
    ch = cw * h / w
    if ch > PHOTO[1] * 0.85:
        ch = PHOTO[1] * 0.85
        cw = ch * w / h
    cx = PHOTO[0] / 2 + rng.uniform(-0.05, 0.05) * PHOTO[0]
    cy = PHOTO[1] / 2 + rng.uniform(-0.05, 0.05) * PHOTO[1]
    q = np.array([[-cw / 2, -ch / 2], [cw / 2, -ch / 2], [cw / 2, ch / 2], [-cw / 2, ch / 2]])
    if tilted:  # rotate about a horizontal or vertical axis by 15-30 degrees: one side shrinks
        t = np.sin(np.deg2rad(rng.uniform(15, 30))) * 0.5
        if rng.random() < 0.5:
            q[:2, 0] *= 1 - t
            q[2:, 0] *= 1 + t / 2
        else:
            q[[0, 3], 1] *= 1 - t
            q[[1, 2], 1] *= 1 + t / 2
    a = np.deg2rad(rng.uniform(-6, 6))
    q = q @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
    q += rng.uniform(-8, 8, q.shape)
    return (q + [cx, cy]).astype(np.float32)


def photograph(medium_img: np.ndarray, card_box: tuple[int, int, int, int], medium: str,
               tilted: bool, rng: np.random.Generator) -> tuple[np.ndarray, list[list[float]]]:
    """Shoot the rendered medium; return the JPEG-ready photo and the card's quad in it."""
    h, w = medium_img.shape[:2]
    quad = _quad(w, h, tilted, rng)
    src = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
    hmat = cv2.getPerspectiveTransform(src, quad)
    bg = np.ones((PHOTO[1], PHOTO[0], 3), np.float32) * rng.uniform(0.15, 0.75, 3)
    bg += cv2.GaussianBlur(rng.normal(0, 0.05, bg.shape).astype(np.float32), (0, 0), 6)
    if medium.startswith("screen"):
        pad = int(0.04 * w)
        big = np.float32([[-pad, -pad], [w - 1 + pad, -pad], [w - 1 + pad, h - 1 + pad], [-pad, h - 1 + pad]])
        frame = cv2.perspectiveTransform(big[None], hmat)[0]
        cv2.fillConvexPoly(bg, frame.astype(np.int32), (0.03, 0.03, 0.035))
    elif medium == "print_cutout":  # a shadow under the cut card
        shadow = cv2.perspectiveTransform(src[None] + 6, hmat)[0]
        cv2.fillConvexPoly(bg, shadow.astype(np.int32), tuple(float(c) * 0.6 for c in bg[0, 0]))
    else:  # the rest of the A4 sheet around the card
        m = 0.35 * w
        sheet = np.float32([[-m, -m], [w - 1 + m, -m], [w - 1 + m, h - 1 + m * 2], [-m, h - 1 + m * 2]])
        cv2.fillConvexPoly(bg, cv2.perspectiveTransform(sheet[None], hmat)[0].astype(np.int32),
                           (0.93, 0.93, 0.9))
    # The lens and the sensor's anti-alias filter blur the medium a little, never enough to
    # remove its pattern: INTER_LINEAR from the finer grid then aliases, which is the moire.
    scale = w / max(np.linalg.norm(quad[1] - quad[0]), 1.0)  # medium pixels per photo pixel
    medium_img = cv2.GaussianBlur(medium_img, (0, 0), scale * rng.uniform(0.3, 0.55))
    warped = cv2.warpPerspective(medium_img, hmat, PHOTO, flags=cv2.INTER_LINEAR, borderValue=(-1, -1, -1))
    mask = cv2.warpPerspective(np.ones((h, w), np.float32), hmat, PHOTO, flags=cv2.INTER_LINEAR)
    img = bg * (1 - mask[..., None]) + np.clip(warped, 0, 1) * mask[..., None]
    # light: a gradient across the frame, and glare (screen, photo paper)
    yy, xx = np.mgrid[0:PHOTO[1], 0:PHOTO[0]].astype(np.float32)
    g = 1 + rng.uniform(-0.18, 0.18) * (xx / PHOTO[0] - 0.5) + rng.uniform(-0.18, 0.18) * (yy / PHOTO[1] - 0.5)
    img *= g[..., None]
    if medium.startswith("screen") or medium == "print_photo" or rng.random() < 0.3:
        gx, gy = rng.uniform(0.2, 0.8) * PHOTO[0], rng.uniform(0.2, 0.8) * PHOTO[1]
        s = rng.uniform(80, 260)
        img += rng.uniform(0.08, 0.35) * np.exp(-((xx - gx) ** 2 + (yy - gy) ** 2) / (2 * s * s))[..., None]
    img = cv2.GaussianBlur(img, (0, 0), rng.uniform(0.4, 1.3))  # defocus, lens
    img += rng.normal(0, rng.uniform(0.005, 0.02), img.shape)  # sensor noise
    # the card's corners inside the medium image
    x0, y0, x1, y1 = card_box
    corners = np.float32([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])
    card_quad = cv2.perspectiveTransform(corners[None], hmat)[0]
    return np.clip(img * 255, 0, 255).astype(np.uint8), [[round(float(x), 1), round(float(y), 1)] for x, y in card_quad]


def main() -> int:
    plan = list(csv.DictReader(PLAN.open(encoding="utf-8")))
    rows = []
    for r in plan:
        card = cv2.cvtColor(cv2.imread(str(DATA / r["image"])), cv2.COLOR_BGR2RGB)
        for kind in ("print", "screen"):
            medium = r[f"{kind}_medium"]
            for shot, tilted in (("frontal", False), ("tilted", True)):
                rng = _rng(r["card"], medium, shot)
                if kind == "print":
                    img = render_print(card, medium, rng)
                    rim = (img.shape[1] - card.shape[1] * 4) // 2
                    box = (rim, rim, img.shape[1] - 1 - rim, img.shape[0] - 1 - rim)
                else:
                    img, box = render_screen(card, medium, r["screen_brightness"], rng)
                photo, quad = photograph(img, box, medium, tilted, rng)
                path = OUT / medium / f"{r['card']}-{shot}.jpg"
                path.parent.mkdir(parents=True, exist_ok=True)
                ok, buf = cv2.imencode(".jpg", cv2.cvtColor(photo, cv2.COLOR_RGB2BGR),
                                       [cv2.IMWRITE_JPEG_QUALITY, int(rng.integers(80, 96))])
                assert ok
                path.write_bytes(buf.tobytes())
                attack = medium + ("" if r["content"] == "genuine" else "+edit")
                rows.append({"path": path.relative_to(DATA).as_posix(), "card": r["card"],
                             "identity": r["identity"], "split": r["split"], "label": "recapture",
                             "attack_type": attack, "content": r["content"], "phone": "simulated",
                             "quad": json.dumps(quad)})  # fmt: skip
        print(f"{r['card']} done", flush=True) if int(r["card"][1:]) % 20 == 19 else None
    with (OUT / "index.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} photos in {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
