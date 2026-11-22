"""The kit for the CCCD recapture set of #4 (FRG-1): what to print, what to show, what to shoot.

    uv run --directory backend --group train python ../data/gen_recapture_kit.py

A recapture is a photo of a copy of the card (a print or a screen) instead of the card. Our
synthetic genuine and edited CCCDs (data/gen_forgeries.py) have no recaptured counterpart, so
the team photographs prints and screens of the *same* card files. A photo of card K then has
document id `synth:<identity>` like the card itself and lands in the same split: the model sees
the same card as genuine, edited and recaptured, and can only tell them apart by the medium.

The rules (docs/tech/data.md, "CCCD recapture protocol", is the full version):

- 200 cards from the tuning identities of forgery-synth (data.md: cards that train or tune #4
  use tuning identities only): 120 whose document is in `train`, 40 in `val`, 40 in `test`
  (split = build_forgery_split's hash of the document id, so it matches the rest of the split).
- Every 5th card of a split shows its *edited* version (an edit, then recaptured: the attack
  that combines both); the others show the genuine card.
- Each card gets one print medium and one screen medium, rotated so every split has every
  medium, and every medium has genuine and edited content:
  print_color (office paper, colour), print_gray (office paper, greyscale), print_photo
  (glossy photo paper, colour), print_cutout (colour print cut to the card's edge, laid on its
  mat), screen_phone, screen_monitor (laptop or desktop monitor).
- Two photos per card and medium: one frontal, one tilted 15-30 degrees. The light rotates per
  sheet (prints) or per card (screens): ceiling, window, lamp. Screens alternate high and low
  brightness. Each medium is shot with at least two different phones (sheets and screen cards
  alternate phone A and B).
- Four ArUco markers (DICT_4X4_1000) sit outside the card's corners, two above, two below,
  ids 4k..4k+3 for card k. They identify the card and give its exact corners in the photo, so
  nobody labels a photo by hand (data/ingest_recaptures.py). They are 3 mm off the card edge:
  outside what the straightened crop keeps, even with the training corner jitter.

Writes data/generated/recapture-kit/ (git-ignored): plan.csv (one row per card), sheets/*.pdf
(A4, cards at their real size 85.6 x 54 mm: print at 100%, never "fit to page"; a 50 mm scale
bar checks it), screens/<medium>/NNN-Kxxx.png (shown full-screen, one after the other).
Deterministic.
"""

import csv
import hashlib
import json
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_cccd import _font  # noqa: E402

DATA = Path(__file__).resolve().parent
SYNTH = DATA / "generated" / "forgery-synth" / "index.csv"
OUT = DATA / "generated" / "recapture-kit"
SEED = "recapture-kit-v1"
SPLIT_SEED = "forgery-split-v1"  # build_forgery_split's document hash
CARDS_PER_SPLIT = {"train": 120, "val": 40, "test": 40}
EDITED_EVERY = 5
PRINT_MEDIA = ("print_color", "print_gray", "print_photo", "print_cutout")
SCREEN_MEDIA = ("screen_phone", "screen_monitor")
MEDIA = PRINT_MEDIA + SCREEN_MEDIA
LIGHTS = ("ceiling", "window", "lamp")
PHONES = ("A", "B")

# Geometry in millimetres, origin at the card's top-left corner.
CARD_MM = (85.6, 54.0)
MARKER_MM = 6.0
GAP_MM = 3.0
DICTIONARY = cv2.aruco.DICT_4X4_1000


def marker_origins() -> list[tuple[float, float]]:
    """Top-left corner of markers c = 0..3 (TL, TR above the card; BR, BL below it)."""
    w, h = CARD_MM
    above, below = -(GAP_MM + MARKER_MM), h + GAP_MM
    return [(0.0, above), (w - MARKER_MM, above), (w - MARKER_MM, below), (0.0, below)]


def marker_corners_mm(c: int) -> np.ndarray:
    """The four corners of marker c, in ArUco's order (its own TL, TR, BR, BL)."""
    x, y = marker_origins()[c]
    s = MARKER_MM
    return np.array([[x, y], [x + s, y], [x + s, y + s], [x, y + s]], dtype=np.float64)


def marker_image(marker_id: int, px: int) -> Image.Image:
    d = cv2.aruco.getPredefinedDictionary(DICTIONARY)
    return Image.fromarray(cv2.aruco.generateImageMarker(d, marker_id, px)).convert(
        "RGB"
    )


def _split(doc_id: str) -> str:
    b = hashlib.sha256(f"{SPLIT_SEED}:{doc_id}".encode()).digest()[0] / 256
    return "train" if b < 0.70 else "val" if b < 0.85 else "test"


def _order(identity: str) -> str:
    return hashlib.sha256(f"{SEED}:{identity}".encode()).hexdigest()


def plan() -> list[dict[str, str]]:
    with SYNTH.open(encoding="utf-8") as f:
        synth = list(csv.DictReader(f))
    genuine = {r["identity"]: r["path"] for r in synth if r["label"] == "genuine"}
    edited = {
        r["identity"]: (r["attack_type"], r["path"])
        for r in synth
        if r["label"] == "edit"
    }
    by_split: dict[str, list[str]] = {s: [] for s in CARDS_PER_SPLIT}
    for identity in sorted(genuine, key=_order):
        s = _split(f"synth:{identity}")
        if len(by_split[s]) < CARDS_PER_SPLIT[s]:
            by_split[s].append(identity)
    rows = []
    for s, identities in by_split.items():
        for i, identity in enumerate(identities):
            is_edit = i % EDITED_EVERY == EDITED_EVERY - 1
            content, image = (
                edited[identity] if is_edit else ("genuine", genuine[identity])
            )
            rows.append({"identity": identity, "split": s, "content": content, "image": image,
                         "print_medium": PRINT_MEDIA[i % len(PRINT_MEDIA)],
                         "screen_medium": SCREEN_MEDIA[(i // len(PRINT_MEDIA)) % 2],
                         "screen_light": LIGHTS[i % len(LIGHTS)],
                         "screen_brightness": ("high", "low")[(i // 2) % 2],
                         "screen_phone": PHONES[i % 2]})  # fmt: skip
    # card ids interleave the splits, so no sheet or screen run is one split
    rows.sort(key=lambda r: _order(r["identity"]))
    for k, r in enumerate(rows):
        r["card"] = f"K{k:03d}"
        r["marker_ids"] = json.dumps([4 * k + c for c in range(4)])
    return rows


# ---- print sheets --------------------------------------------------------------------------

DPI = 300
A4_MM = (210.0, 297.0)
COLS, ROWS_PER_SHEET = 2, 3
CELL_MM = (95.0, 82.0)  # card plus markers plus label
MARGIN_MM = (14.0, 22.0)


def _px(mm: float) -> int:
    return round(mm * DPI / 25.4)


def _sheet(cards: list[dict[str, str]], title: str, *, markers: bool, card_face: bool,
           cut_line: bool) -> Image.Image:  # fmt: skip
    page = Image.new("RGB", (_px(A4_MM[0]), _px(A4_MM[1])), "white")
    draw = ImageDraw.Draw(page)
    small, tiny = _font(None, _px(3.2)), _font(None, _px(2.4))
    draw.text((_px(MARGIN_MM[0]), _px(8)), title, fill="black", font=small)
    for n, r in enumerate(cards):
        col, row = n % COLS, n // COLS
        ox = MARGIN_MM[0] + col * CELL_MM[0]
        oy = MARGIN_MM[1] + GAP_MM + MARKER_MM + row * CELL_MM[1]
        box = (_px(ox), _px(oy), _px(ox + CARD_MM[0]), _px(oy + CARD_MM[1]))
        if card_face:
            card = Image.open(DATA / r["image"]).convert("RGB")
            page.paste(card.resize((box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS),
                       box[:2])  # fmt: skip
        if cut_line or not card_face:
            draw.rectangle(box, outline=(150, 150, 150), width=2)
        if not card_face:
            draw.text(((box[0] + box[2]) // 2, (box[1] + box[3]) // 2), f"{r['card']} here",
                      fill=(150, 150, 150), font=small, anchor="mm")  # fmt: skip
        if markers:
            for c, mid in enumerate(json.loads(r["marker_ids"])):
                mx, my = marker_origins()[c]
                page.paste(
                    marker_image(mid, _px(MARKER_MM)), (_px(ox + mx), _px(oy + my))
                )
        # between the two bottom markers, so a photo of the card shows which card it is
        draw.text((_px(ox + MARKER_MM + 2), _px(oy + CARD_MM[1] + GAP_MM + 1)),
                  r["card"], fill="black", font=small)  # fmt: skip
    bar_y = A4_MM[1] - 14
    draw.line([(_px(MARGIN_MM[0]), _px(bar_y)), (_px(MARGIN_MM[0] + 50), _px(bar_y))],
              fill="black", width=_px(0.6))  # fmt: skip
    draw.text((_px(MARGIN_MM[0]), _px(bar_y + 1.5)),
              "50 mm: measure it. Print at 100% (actual size), never 'fit to page'.",
              fill="black", font=tiny)  # fmt: skip
    return page


def sheets(rows: list[dict[str, str]]) -> dict[str, int]:
    out = OUT / "sheets"
    out.mkdir(parents=True, exist_ok=True)
    per = COLS * ROWS_PER_SHEET
    counts = {}
    for medium in PRINT_MEDIA:
        cards = [r for r in rows if r["print_medium"] == medium]
        pages, mats = [], []
        for s in range(0, len(cards), per):
            group, n = cards[s : s + per], s // per + 1
            light, phone = LIGHTS[(n - 1) % len(LIGHTS)], PHONES[(n - 1) % 2]
            for r in group:
                r["print_sheet"], r["print_light"], r["print_phone"] = (
                    str(n),
                    light,
                    phone,
                )
            head = (f"MẪU / SPECIMEN – SYNTHETIC   {medium}  sheet {n}   "
                    f"light: {light}   phone: {phone}")  # fmt: skip
            cutout = medium == "print_cutout"
            pages.append(
                _sheet(group, head, markers=not cutout, card_face=True, cut_line=cutout)
            )
            if cutout:
                mats.append(_sheet(group, f"{head}   MAT: lay each cut card on its outline",
                                   markers=True, card_face=False, cut_line=True))  # fmt: skip
        if (
            medium == "print_gray"
        ):  # printers differ; the file is grey so every printer agrees
            pages = [ImageOps.grayscale(p).convert("RGB") for p in pages]
        pages[0].save(out / f"{medium}.pdf", save_all=True, append_images=pages[1:],
                      resolution=DPI)  # fmt: skip
        if mats:
            mats[0].save(out / "print_cutout_mat.pdf", save_all=True, append_images=mats[1:],
                         resolution=DPI)  # fmt: skip
        counts[medium] = len(pages)
    return counts


# ---- screens -------------------------------------------------------------------------------

SCREEN_PX = (1920, 1200)
SCREEN_CARD_W = 1300  # px; the markers scale with it


def screen_image(r: dict[str, str]) -> Image.Image:
    k = SCREEN_CARD_W / CARD_MM[0]  # px per mm
    canvas = Image.new("RGB", SCREEN_PX, "white")
    ox = (SCREEN_PX[0] - SCREEN_CARD_W) // 2
    oy = round((SCREEN_PX[1] - CARD_MM[1] * k) / 2)
    card = Image.open(DATA / r["image"]).convert("RGB")
    canvas.paste(card.resize((SCREEN_CARD_W, round(CARD_MM[1] * k)), Image.Resampling.LANCZOS),
                 (ox, oy))  # fmt: skip
    for c, mid in enumerate(json.loads(r["marker_ids"])):
        mx, my = marker_origins()[c]
        canvas.paste(
            marker_image(mid, round(MARKER_MM * k)),
            (ox + round(mx * k), oy + round(my * k)),
        )
    # between the two bottom markers, clear of their white border
    ImageDraw.Draw(canvas).text(
        (SCREEN_PX[0] // 2, oy + round((CARD_MM[1] + GAP_MM + MARKER_MM / 2) * k)),
        f"{r['card']}  {r['screen_medium']}  light: {r['screen_light']}  "
        f"brightness: {r['screen_brightness']}  phone: {r['screen_phone']}",
        fill=(120, 120, 120), font=_font(None, 26), anchor="mm")  # fmt: skip
    return canvas


def screens(rows: list[dict[str, str]]) -> dict[str, int]:
    counts = {}
    for medium in SCREEN_MEDIA:
        cards = [r for r in rows if r["screen_medium"] == medium]
        d = OUT / "screens" / medium
        d.mkdir(parents=True, exist_ok=True)
        for n, r in enumerate(cards, 1):
            r["screen_file"] = f"{n:03d}-{r['card']}.png"
            screen_image(r).save(d / r["screen_file"])
        counts[medium] = len(cards)
    return counts


PLAN_FIELDS = ["card", "marker_ids", "identity", "split", "content", "image", "print_medium",
               "print_sheet", "print_light", "print_phone", "screen_medium", "screen_file",
               "screen_light", "screen_brightness", "screen_phone"]  # fmt: skip


def main() -> int:
    if OUT.exists():
        print(f"{OUT} exists: the kit is generated once (photos refer to its marker ids)",
              file=sys.stderr)  # fmt: skip
        return 1
    rows = plan()
    n_sheets = sheets(rows)
    n_screens = screens(rows)
    with (OUT / "plan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=PLAN_FIELDS)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["card"]))
    shots = 2 * 2 * len(rows)
    print(
        f"{len(rows)} cards  sheets {n_sheets}  screen images {n_screens}  photos to take {shots}"
    )
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
