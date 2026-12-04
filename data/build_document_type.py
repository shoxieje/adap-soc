"""DOC-1 v4: diverse development captures and an independent, unscored test set.

Images stay ignored; frozen manifests go in data/manifests. Documents, portraits,
source identities and exact bytes are audited. No model is run on test images.
"""

import argparse
import csv
import hashlib
import json
import random
import re
from collections import Counter
from datetime import date
from pathlib import Path

from build_demo_samples import _back
from document_type_render import (
    TEST_FAMILIES,
    TRAIN_FAMILIES,
    mark,
    negative,
    photograph,
)
from gen_cccd import generate_fields, render
from PIL import Image, ImageDraw

from ekyc.checks.document.forgery_features import straighten
from ekyc.checks.document.type_dataset import FIELDS, audit_records, records_digest
from ekyc.io import file_sha256, write_once

VERSION = "document-type-v4"
SEED = 20261203
FACE = re.compile(r"(generated(?:\.photos)?(?:_v\d+)?_\d+)")


def canonical(source: str, document: str) -> str:
    if source in {"dlc", "sidtd"}:
        return f"midv2020:{document}"
    return document if document.startswith(f"{source}:") else f"{source}:{document}"


def portrait_id(path: Path) -> str:
    match = FACE.match(path.stem)
    return f"idnet:{match[1]}" if match else ""


def save_row(
    out: Path,
    rows: list[dict[str, str]],
    image: Image.Image,
    *,
    split: str,
    group: str,
    portrait: str,
    label: str,
    family: str,
    source: str,
    profile: str,
    quality: str = "pass",
    source_sha256: str = "",
) -> None:
    key = hashlib.sha256(f"{split}:{group}:{label}:{profile}".encode()).hexdigest()[:24]
    relative = f"images/{split}/{key}.jpg"
    image.save(out / relative, quality=88)
    rows.append(
        dict(
            path=relative,
            sha256=file_sha256(out / relative),
            label=label,
            split=split,
            group=group,
            portrait=portrait,
            family=family,
            source=source,
            profile=profile,
            quality=quality,
            source_sha256=source_sha256,
            watermarked="true",
        )
    )


def build(out: Path, source_root: Path, extra_root: Path, freeze_dir: Path) -> None:
    if out.exists():
        raise FileExistsError(out)
    public_manifest = source_root / "manifests/forgery-split-v2.csv"
    with public_manifest.open() as f:
        public = list(csv.DictReader(f))
    faces = sorted((source_root / "raw/golden/sd-faces").glob("*.png"))
    if len(faces) < 300:
        raise ValueError("pinned public synthetic portraits are missing")
    lineage = json.loads(
        (Path(__file__).parent / "manifests/document-type-v4-lineage.json").read_text()
    )
    if lineage["baseline_model"] != "DOC-1/r02" or not lineage["groups"]:
        raise ValueError("frozen baseline lineage is required")
    prior_groups, prior_portraits, prior_hashes = (
        set(lineage["groups"]),
        set(lineage["portraits"]),
        set(lineage["hashes"]),
    )
    extra = {
        family: json.loads((extra_root / f"{family}.json").read_text())
        for family in ("ALB", "CA")
    }
    ca = [
        r
        for r in extra["CA"]["images"]
        if r["portrait_id"] not in prior_portraits and r["sha256"] not in prior_hashes
    ][:120]
    if len(ca) < 80:
        raise ValueError("not enough independent unseen-family documents")
    reserved = {r["portrait_id"] for r in ca}
    # Prevent an EST/ALB shared synthetic portrait moving between development splits.
    existing_idnet = {
        portrait_id(Path(r["path"])) for r in public if r["source"] == "idnet"
    }
    for part in ("train", "val", "test"):
        (out / "images" / part).mkdir(parents=True, exist_ok=True)
    rows = []
    plan = dict(
        version=VERSION,
        seed=SEED,
        supported_scope="own watermarked specimen front/back only",
        synthetic_captures=True,
        actual_device_holdout=False,
        prior_model="DOC-1/r02",
        test_never_scored=True,
        source_manifest_sha256=file_sha256(public_manifest),
        extra_source_index_sha256={
            k: file_sha256(extra_root / f"{k}.json") for k in extra
        },
        test_family="IDNet CA",
        development_family="IDNet ALB",
        test_other_families=TEST_FAMILIES,
    )
    write_once(out / "plan.json", json.dumps(plan, indent=2) + "\n")
    font = Path("/System/Library/Fonts/Supplemental/Courier New.ttf")
    if not font.exists():
        font = Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
    for split, start, count, pool in (
        ("train", 10000, 240, (0, 160)),
        ("val", 50000, 60, (160, 200)),
        ("test", 90000, 60, (240, 316)),
    ):
        for offset in range(count):
            seed = start + offset
            face = faces[pool[0] + offset % (pool[1] - pool[0])] if offset % 5 else None
            portrait = f"sd:{file_sha256(face)}" if face else ""
            body_font = font if split == "test" else None
            front = render(
                generate_fields(random.Random(seed), date(2026, 12, 3)), face, body_font
            )
            if offset % 7 == 0:
                ImageDraw.Draw(front).rectangle(
                    (575, 120, 650, 138), fill=(225, 238, 226)
                )
            families = TEST_FAMILIES if split == "test" else TRAIN_FAMILIES
            family = families[offset % len(families)]
            cards = {
                "specimen_front": front,
                "specimen_back": _back(str(seed)),
                "other_document": negative(seed, face, family, body_font),
            }
            for number, (label, card) in enumerate(cards.items()):
                for profile in (
                    "flat",
                    "tilted",
                    "jpeg" if split == "test" else "low_light",
                ):
                    image = photograph(
                        card, seed + 100000 * (number + 1), profile, split == "test"
                    )
                    save_row(
                        out,
                        rows,
                        image,
                        split=split,
                        group=f"specimen:{seed}",
                        portrait=portrait,
                        label=label,
                        family=family if label == "other_document" else "specimen",
                        source="generated",
                        profile=profile,
                    )
                if split == "test" and offset < 20:
                    profile = ("blur", "glare", "crop")[offset % 3]
                    save_row(
                        out,
                        rows,
                        photograph(card, seed + 19, profile, True),
                        split=split,
                        group=f"specimen:{seed}",
                        portrait=portrait,
                        label=label,
                        family=family if label == "other_document" else "specimen",
                        source="generated",
                        profile=profile,
                        quality="retake",
                    )
            if offset % 40 == 0:
                print(
                    f"{split}: {offset + 1}/{count} generated document groups",
                    flush=True,
                )
    eligible = [
        r
        for r in public
        if r["source"] in {"dlc", "sidtd", "fantasyid", "idnet"}
        and r["split"] in {"train", "val"}
        and r["label"] == "genuine"
    ]
    random.Random(SEED).shuffle(eligible)
    chosen = set()
    counts = Counter()
    known_test = 0
    for item in eligible:
        group = canonical(item["source"], item["doc_id"])
        if group in chosen:
            continue
        portrait = portrait_id(Path(item["path"])) if item["source"] == "idnet" else ""
        if portrait in reserved:
            continue
        split = item["split"]
        source = item["source"]
        if (
            group not in prior_groups
            and portrait not in prior_portraits
            and known_test < 80
        ):
            split = "test"
            source = "public_known_holdout"
            if portrait:
                reserved.add(portrait)
        limit = 80 if split in {"train", "test"} else 25
        if counts[(split, source)] >= limit:
            continue
        path = source_root / item["path"]
        if file_sha256(path) != item["sha256"]:
            raise ValueError("public source checksum mismatch")
        with Image.open(path) as opened:
            image = opened.convert("RGB")
        if item["quad"]:
            image = straighten(image, tuple(tuple(p) for p in json.loads(item["quad"])))
        save_row(
            out,
            rows,
            mark(image.resize((1024, 648))),
            split=split,
            group=group,
            portrait=portrait,
            label="other_document",
            family=item["source"],
            source=source,
            profile="public_capture",
            source_sha256=item["sha256"],
        )
        counts[(split, source)] += 1
        chosen.add(group)
        if split == "test":
            known_test += 1
    for family in ("ALB", "CA"):
        for item in ca if family == "CA" else extra[family]["images"]:
            if family == "ALB" and (
                item["portrait_id"] in reserved or item["portrait_id"] in existing_idnet
            ):
                continue
            split = (
                "test"
                if family == "CA"
                else "val"
                if int(hashlib.sha256(item["portrait_id"].encode()).hexdigest()[:8], 16)
                % 5
                == 0
                else "train"
            )
            path = extra_root / item["path"]
            if file_sha256(path) != item["sha256"]:
                raise ValueError("new source checksum mismatch")
            with Image.open(path) as opened:
                image = mark(opened.convert("RGB").resize((1024, 648)))
            save_row(
                out,
                rows,
                image,
                split=split,
                group=item["document_id"],
                portrait=item["portrait_id"],
                label="other_document",
                family=f"IDNet-{family}",
                source="idnet_extra",
                profile="public_unseen_family" if family == "CA" else "public_capture",
                source_sha256=item["sha256"],
            )
    audit = audit_records(
        rows,
        prior_groups=prior_groups,
        prior_portraits=prior_portraits,
        prior_hashes=prior_hashes,
    )
    audit.update(test_scored=False, actual_device_holdout=False)
    for role, parts in (("development", {"train", "val"}), ("test", {"test"})):
        target = out / f"{role}.csv"
        with target.open("x", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerows(r for r in rows if r["split"] in parts)
        write_once(freeze_dir / f"{VERSION}-{role}.csv", target.read_bytes())
    lock = {
        **plan,
        "development_manifest_sha256": file_sha256(out / "development.csv"),
        "test_manifest_sha256": file_sha256(out / "test.csv"),
        "test_records_sha256": records_digest(
            [r for r in rows if r["split"] == "test"]
        ),
        "audit": audit,
    }
    write_once(out / "dataset.json", json.dumps(lock, indent=2) + "\n")
    write_once(freeze_dir / f"{VERSION}.json", json.dumps(lock, indent=2) + "\n")
    print(json.dumps(audit, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument(
        "--source-root",
        type=Path,
        required=True,
        help="existing project data/ directory",
    )
    parser.add_argument(
        "--extra-root",
        type=Path,
        default=Path(__file__).parent / "raw/document-type-extra",
    )
    parser.add_argument(
        "--freeze-dir", type=Path, default=Path(__file__).parent / "manifests"
    )
    args = parser.parse_args()
    build(args.out, args.source_root, args.extra_root, args.freeze_dir)
