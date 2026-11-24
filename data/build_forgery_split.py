"""Freeze forgery-split v2 for #4 (FRG-1): data/manifests/forgery-split-v2.csv (+ .json summary).

    uv run --directory backend python ../data/build_forgery_split.py

Run after data/download/forgery.py, data/gen_forgeries.py and data/ingest_recaptures.py (the
team's photos of the recapture kit, docs/tech/data.md "CCCD recapture protocol"). One row per
image:
`sample_id, path, sha256, source, label, attack_type, doc_id, side, split, quad`.

Labels: `genuine`, `recapture` (a paper copy or a screen photographed), `edit` (digitally
changed). Sources and what they give:

| source | genuine | recapture | edit |
|---|---|---|---|
| dlc | `or`: laminated mock IDs, phone video frames | `cg`, `cc`: grey / colour paper copies; `re`: screen | - |
| sidtd | reals (dewarped frames, flat templates) | - | fakes: crop-and-replace, inpaint-and-rewrite |
| fantasyid | bonafide (phones, scanner) | - | digital edits after capture (face, text) |
| idnet | positive (Estonia, synthetic) | - | six fraud types (sampled, `IDNET_PER_TYPE`) |
| synth | our CCCD cards (tuning identities) | - | portrait swap, field edit, inpaint |
| synth_recapture | - | phone photos of prints and screens of synth cards (`+edit`: of the edited card) | - |

Splits are by **document**, never by image: every image of one document (all its frames, its
forgeries, its copies) lands in one split. DLC and SIDTD are both built from MIDV-2020's mock
documents, so they share document ids (`alb_id_14`) and one rule. FantasyID's official split is
not used: it puts the same card in train and test (a bona fide in one, its edit in the other).
Every source: a seeded hash of the document id, `train` 70% / `val` 15% / `test` 15%. A
recapture photo of synth card X has X's document id (`synth:<identity>`), so the same card is
genuine, edited and recaptured within one split. Deterministic; written once.
"""

import csv
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

DATA = Path(__file__).resolve().parent
RAW = DATA / "raw" / "forgery"
VERSION = "forgery-split-v2"
OUT = DATA / "manifests" / f"{VERSION}.csv"
SEED = "forgery-split-v1"  # the document hash since v1: a document never changes split
IDNET_PER_TYPE = 250  # per fraud type; genuine IDNet rows: IDNET_PER_TYPE * 6
FIELDS = ["sample_id", "path", "sha256", "source", "label", "attack_type", "doc_id", "side",
          "split", "quad"]  # fmt: skip


def _split(doc_id: str) -> str:
    b = hashlib.sha256(f"{SEED}:{doc_id}".encode()).digest()[0] / 256
    return "train" if b < 0.70 else "val" if b < 0.85 else "test"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _row(path: Path, source: str, label: str, attack: str, doc_id: str, split: str,
         quad: list[list[float]] | None = None, side: str = "front") -> dict[str, str]:  # fmt: skip
    rel = path.relative_to(DATA).as_posix()
    return {
        "sample_id": hashlib.sha256(rel.encode()).hexdigest()[:16],
        "path": rel,
        "sha256": _sha256(path),
        "source": source,
        "label": label,
        "attack_type": attack,
        "doc_id": doc_id,
        "side": side,
        "split": split,
        "quad": json.dumps(quad) if quad else "",
    }


# ---- sources -------------------------------------------------------------------------------

DLC_LABEL = {"or": ("genuine", "none"), "cg": ("recapture", "print_gray"),
             "cc": ("recapture", "print_color"), "re": ("recapture", "screen")}  # fmt: skip


def _via_quad(annotation: dict, frame: str) -> list[list[float]] | None:
    """The document quad of one frame from a MIDV-2020 / VIA annotation, TL TR BR BL."""
    for meta in annotation.get("_via_img_metadata", {}).values():
        if meta.get("filename") != frame:
            continue
        for region in meta.get("regions", []):
            shape = region.get("shape_attributes", {})
            if (
                shape.get("name") == "polygon"
                and len(shape.get("all_points_x", [])) == 4
            ):
                return [[float(x), float(y)] for x, y in
                        zip(shape["all_points_x"], shape["all_points_y"], strict=True)]  # fmt: skip
    return None


def dlc() -> list[dict[str, str]]:
    rows = []
    for kind, (label, attack) in DLC_LABEL.items():
        for clip in sorted((RAW / "dlc" / kind / "clips" / "images").glob("*/*")):
            code, name = clip.parent.name, clip.name  # e.g. alb_id, 00.or0001
            doc = f"{code}_{int(name.split('.')[0]):02d}"
            ann_path = (
                RAW / "dlc" / kind / "clips" / "annotations" / code / f"{name}.json"
            )
            ann = json.loads(ann_path.read_text()) if ann_path.is_file() else {}
            for frame in sorted(clip.glob("*.jpg")):
                quad = _via_quad(ann, frame.name)
                if quad is None:
                    continue  # a frame without corners cannot be straightened
                rows.append(_row(frame, "dlc", label, attack, doc, _split(doc), quad))
    return rows


SIDTD_DOC = re.compile(r"^([a-z]+_[a-z]+)_(\d+)")


def sidtd() -> list[dict[str, str]]:
    rows = []
    root = RAW / "sidtd"
    for sub in ("clips_cropped", "templates"):
        for lab, label in (("reals", "genuine"), ("fakes", "edit")):
            for img in sorted((root / sub / "Images" / lab).glob("*.jpg")):
                m = SIDTD_DOC.match(img.stem)
                if not m:
                    continue
                doc = f"{m[1]}_{int(m[2]):02d}"
                attack = "none"
                if label == "edit":
                    ann_dir = "annotations" if sub == "clips_cropped" else "Annotations"
                    stem = img.stem.removesuffix("_dewarped")
                    info = next(
                        (root / sub / ann_dir / "fakes").glob(f"{stem}*.json"), None
                    )
                    ctype = (
                        json.loads(info.read_text()).get("ctype", "") if info else ""
                    )
                    attack = ctype.lower() or "unknown"
                rows.append(_row(img, "sidtd", label, attack, doc, _split(doc)))
    return rows


def fantasyid() -> list[dict[str, str]]:
    rows = []
    root = RAW / "fantasyid" / "FantasyID"
    for part in ("train", "test"):
        with (root / f"{part}.csv").open(encoding="utf-8") as f:
            for r in csv.DictReader(f):
                path = root / r["path"]
                if not path.is_file():
                    continue
                card = re.sub(r"\.\w+$", "", path.name)  # one physical card, any device
                doc = f"fantasyid:{card}"
                split = _split(
                    doc
                )  # by card: the official split shares cards (see above)
                label = "edit" if r["is_attack"] == "True" else "genuine"
                attack = r["attack_type"] if label == "edit" else "none"
                rows.append(_row(path, "fantasyid", label, attack, doc, split))
    return rows


IDNET_BASE = re.compile(r"^(generated(?:\.photos_v\d+)?_\d+)")


def idnet() -> list[dict[str, str]]:
    rng = random.Random(SEED)
    root = RAW / "idnet" / "EST"
    rows = []
    frauds = sorted(
        d for d in root.iterdir() if d.is_dir() and d.name.startswith("fraud")
    )
    for d in [root / "positive", *frauds]:
        files = sorted(d.glob("*.*"))
        n = IDNET_PER_TYPE * (len(frauds) if d.name == "positive" else 1)
        for img in rng.sample(files, min(n, len(files))):
            m = IDNET_BASE.match(img.stem)
            doc = f"idnet:{m[1] if m else img.stem}"
            label = "genuine" if d.name == "positive" else "edit"
            attack = "none" if label == "genuine" else re.sub(r"^fraud\d+_", "", d.name)
            rows.append(_row(img, "idnet", label, attack, doc, _split(doc)))
    return rows


def synth() -> list[dict[str, str]]:
    rows = []
    with (DATA / "generated" / "forgery-synth" / "index.csv").open(
        encoding="utf-8"
    ) as f:
        for r in csv.DictReader(f):
            doc = f"synth:{r['identity']}"
            rows.append(_row(DATA / r["path"], "synth", r["label"], r["attack_type"], doc,
                             _split(doc)))  # fmt: skip
    return rows


def synth_recapture() -> list[dict[str, str]]:
    rows = []
    with (DATA / "generated" / "forgery-recapture" / "index.csv").open(
        encoding="utf-8"
    ) as f:
        for r in csv.DictReader(f):
            doc = f"synth:{r['identity']}"
            if _split(doc) != r["split"]:
                raise ValueError(f"{r['path']}: the kit planned {r['split']}, the hash says "
                                 f"{_split(doc)}")  # fmt: skip
            rows.append(_row(DATA / r["path"], "synth_recapture", "recapture", r["attack_type"],
                             doc, r["split"], json.loads(r["quad"])))  # fmt: skip
    return rows


def main() -> int:
    if OUT.exists():
        print(f"{OUT.name} exists: a frozen split is never rewritten", file=sys.stderr)
        return 1
    rows = []
    for name, fn in (("dlc", dlc), ("sidtd", sidtd), ("fantasyid", fantasyid),
                     ("idnet", idnet), ("synth", synth),
                     ("synth_recapture", synth_recapture)):  # fmt: skip
        got = fn()
        print(
            f"{name:10s} {len(got):6d}  {dict(Counter(r['label'] for r in got))}",
            flush=True,
        )
        rows += got
    # one document, one split, across sources (DLC and SIDTD share MIDV documents)
    by_doc: dict[str, set[str]] = {}
    for r in rows:
        by_doc.setdefault(r["doc_id"], set()).add(r["split"])
    leaks = [d for d, s in by_doc.items() if len(s) > 1]
    if leaks:
        print(f"documents in more than one split: {leaks[:5]}", file=sys.stderr)
        return 1
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    summary = {
        "version": VERSION,
        "rows": len(rows),
        "csv_sha256": _sha256(OUT),
        "by_split_label": {
            f"{s}/{lab}": n
            for (s, lab), n in sorted(
                Counter((r["split"], r["label"]) for r in rows).items()
            )
        },  # fmt: skip
        "by_source_split": {
            f"{src}/{s}": n
            for (src, s), n in sorted(
                Counter((r["source"], r["split"]) for r in rows).items()
            )
        },  # fmt: skip
        "by_attack": dict(sorted(Counter(r["attack_type"] for r in rows).items())),
        "documents": len(by_doc),
    }
    OUT.with_suffix(".json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
