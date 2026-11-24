"""Index the CCCD recapture photos for #4 (FRG-1): which card, which medium, where its corners are.

    uv run --directory backend --group train python ../data/ingest_recaptures.py

Reads data/raw/recapture/<medium>/*.jpg (the folder names the medium: print_color, print_gray,
print_photo, print_cutout, screen_phone, screen_monitor) and the kit's plan.csv
(data/gen_recapture_kit.py). For each photo: the ArUco markers name the card (ids 4k..4k+3) and,
through a homography from their known positions around the card, give the card's four corners
(TL, TR, BR, BL, image pixels). The card is the one at the centre of the photo (a neighbour on
the sheet may be partly in frame). The phone model comes from EXIF.

A photo is rejected, with the reason, when it is not a JPEG (set the camera to "Most
Compatible"), when no card with three of its markers found (or two diagonal ones) covers the
centre of the photo, when
the card was planned for another medium (wrong folder), or when a corner of the card falls
outside the photo. Then the coverage is checked against the plan:
every card has two photos in each of its two media, and every medium has at least two phone
models. Rejected photos and gaps are listed for a retake; the index holds the accepted photos.

Writes data/generated/forgery-recapture/index.csv: path, card, identity, split, label
(`recapture`), attack_type (the medium, `+edit` when the card shown was the edited one), content,
phone, quad. data/build_forgery_split.py reads it. Exit 1 while anything is rejected or missing.
"""

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import cv2
import numpy as np
from PIL import ExifTags, Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from gen_recapture_kit import (  # noqa: E402
    CARD_MM,
    DICTIONARY,
    MEDIA,
    marker_corners_mm,
)

DATA = Path(__file__).resolve().parent
RAW = DATA / "raw" / "recapture"
PLAN = DATA / "generated" / "recapture-kit" / "plan.csv"
OUT = DATA / "generated" / "forgery-recapture" / "index.csv"
SHOTS_PER_MEDIUM = 2
MIN_PHONES = 2
FIELDS = [
    "path",
    "card",
    "identity",
    "split",
    "label",
    "attack_type",
    "content",
    "phone",
    "quad",
]


class Rejected(Exception):
    pass


def _detector() -> cv2.aruco.ArucoDetector:
    return cv2.aruco.ArucoDetector(
        cv2.aruco.getPredefinedDictionary(DICTIONARY), cv2.aruco.DetectorParameters()
    )


def _quad(found: dict[int, np.ndarray]) -> np.ndarray | None:
    """The card's corners from its markers found in the photo (marker id -> 4 corners)."""
    src = np.concatenate([marker_corners_mm(i % 4) for i in sorted(found)])
    dst = np.concatenate([found[i] for i in sorted(found)])
    h, _ = cv2.findHomography(src, dst)
    if h is None:
        return None
    w, ht = CARD_MM
    card = np.array([[[0, 0], [w, 0], [w, ht], [0, ht]]], dtype=np.float64)
    return cv2.perspectiveTransform(card, h).reshape(4, 2)


def card_quad(
    gray: np.ndarray, detector: cv2.aruco.ArucoDetector
) -> tuple[int, np.ndarray]:
    """(card index, its corners TL TR BR BL in image pixels) from the markers in a photo.

    On a print sheet a neighbour's markers can be in the frame too: the card is the one whose
    quad contains the centre of the photo. A quad needs three of the card's markers, or two
    on a diagonal: two on one edge extrapolate the far edge badly.
    """
    corners, ids, _ = detector.detectMarkers(gray)
    if ids is None:
        raise Rejected("no marker found")
    by_card: dict[int, dict[int, np.ndarray]] = defaultdict(dict)
    for i, c in zip(ids.flatten(), corners, strict=True):
        by_card[int(i) // 4][int(i)] = c.reshape(4, 2)
    centre = (gray.shape[1] / 2, gray.shape[0] / 2)
    hits = []
    for k, found in by_card.items():
        corners = {i % 4 for i in found}
        quad = (
            _quad(found) if len(corners) >= 3 or corners in ({0, 2}, {1, 3}) else None
        )
        if (
            quad is not None
            and cv2.pointPolygonTest(quad.astype(np.float32), centre, False) > 0
        ):
            hits.append((k, quad))
    if len(hits) != 1:
        raise Rejected("no card with three markers (or two diagonal) at the centre of the "
                       "photo: centre the card, keep glare and fingers off the markers")  # fmt: skip
    return hits[0]


def _phone(img: Image.Image) -> str:
    exif = img.getexif()
    make = str(exif.get(ExifTags.Base.Make, "")).strip()
    model = str(exif.get(ExifTags.Base.Model, "")).strip()
    return f"{make} {model}".strip() or "unknown"


def main() -> int:
    with PLAN.open(encoding="utf-8") as f:
        plan = {int(r["card"][1:]): r for r in csv.DictReader(f)}
    detector = _detector()
    rows, rejected = [], []
    for medium_dir in sorted(p for p in RAW.iterdir() if p.is_dir()):
        medium = medium_dir.name
        if medium not in MEDIA:
            rejected.append((str(medium_dir), f"unknown medium folder; one of {MEDIA}"))
            continue
        for path in sorted(p for p in medium_dir.iterdir() if p.is_file()):
            rel = path.relative_to(DATA).as_posix()
            try:
                if path.suffix.lower() not in (".jpg", ".jpeg"):
                    raise Rejected("not a JPEG: set the camera to 'Most Compatible'")
                img = Image.open(path)
                phone = _phone(img)
                gray = np.asarray(img.convert("L"))  # EXIF orientation is not applied:
                # the quad is in the stored pixels, which is what training reads
                k, quad = card_quad(gray, detector)
                if k not in plan:
                    raise Rejected(f"card K{k:03d} is not in the plan")
                card = plan[k]
                if medium not in (card["print_medium"], card["screen_medium"]):
                    raise Rejected(f"{card['card']} was planned for {card['print_medium']} and "
                                   f"{card['screen_medium']}, not {medium}")  # fmt: skip
                hgt, wid = gray.shape
                if (
                    (quad < 0).any()
                    or (quad[:, 0] >= wid).any()
                    or (quad[:, 1] >= hgt).any()
                ):
                    raise Rejected("the card is cut off by the frame edge")
            except Rejected as e:
                rejected.append((rel, str(e)))
                continue
            content = card["content"]
            rows.append({"path": rel, "card": card["card"], "identity": card["identity"],
                         "split": card["split"], "label": "recapture",
                         "attack_type": medium if content == "genuine" else f"{medium}+edit",
                         "content": content, "phone": phone,
                         "quad": json.dumps([[round(float(x), 1), round(float(y), 1)]
                                             for x, y in quad])})  # fmt: skip

    shots = Counter((r["card"], r["attack_type"].split("+")[0]) for r in rows)
    missing = []
    for card in plan.values():
        for medium in (card["print_medium"], card["screen_medium"]):
            got = shots[(card["card"], medium)]
            if got < SHOTS_PER_MEDIUM:
                missing.append(f"{card['card']} {medium}: {got}/{SHOTS_PER_MEDIUM}")
    phones: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        phones[r["attack_type"].split("+")[0]].add(r["phone"])
    few_phones = [
        f"{m}: {sorted(phones[m])}" for m in MEDIA if len(phones[m]) < MIN_PHONES
    ]

    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    by = Counter((r["split"], r["attack_type"]) for r in rows)
    print(f"accepted {len(rows)}  rejected {len(rejected)}  missing {len(missing)}")
    for (s, a), n in sorted(by.items()):
        print(f"  {s:5s} {a:22s} {n}")
    for rel, why in rejected:
        print(f"REJECTED {rel}: {why}")
    for m in missing:
        print(f"MISSING {m}")
    for p in few_phones:
        print(f"FEW PHONES {p}")
    print(f"wrote {OUT}")
    return 1 if rejected or missing or few_phones else 0


if __name__ == "__main__":
    sys.exit(main())
