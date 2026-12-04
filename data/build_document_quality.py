"""Fresh reference-audited quality/routing data. Materialize holdout only after flow freeze."""

import argparse
import csv
import hashlib
import json
import random
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from build_demo_samples import _back
from document_type_render import mark, negative
from gen_cccd import generate_fields, render
from PIL import Image, ImageDraw, ImageFilter

from ekyc.io import file_sha256, write_once

ROOT = Path(__file__).resolve().parents[1]


def exposure_catalogue():
    old = json.loads(
        (ROOT / "data/manifests/document-type-v4-lineage.json").read_text()
    )
    groups, portraits, hashes = (
        set(old["groups"]),
        set(old["portraits"]),
        set(old["hashes"]),
    )
    for part in ["development", "test"]:
        with (ROOT / f"data/manifests/document-type-v4-{part}.csv").open() as stream:
            for row in csv.DictReader(stream):
                groups.add(row["group"])
                portraits.add(row["portrait"])
                hashes.update([row["sha256"], row["source_sha256"]])
    return groups, portraits, hashes


def critical_ink(card):
    rgb = np.asarray(card).astype(np.int16)
    mask = (rgb.max(2) < 170) & (rgb.max(2) - rgb.min(2) < 65)
    region = np.zeros(mask.shape, bool)
    region[82:478, 248:824] = True
    mask &= region
    _, labels, stats, _ = cv2.connectedComponentsWithStats(
        mask.astype(np.uint8), connectivity=8
    )
    text = np.zeros(mask.shape, bool)
    for index, (_, _, _, height, area) in enumerate(stats[1:], start=1):
        if height <= 38 and area >= 3:
            text |= labels == index
    return text


def damage(card, profile, rng):
    image = card.copy()
    ink = critical_ink(card)
    audit = {
        "critical_ink_pixels": int(ink.sum()),
        "occluded_ink_fraction": 0.0,
        "removed_ink_fraction": 0.0,
        "contrast_retained": 1.0,
        "psf_sigma": 0.0,
    }
    if not ink.any():
        raise ValueError("missing independent reference print")
    if profile in {"glare_text", "blank_highlight"}:
        box = (242, 145, 680, 338) if profile == "glare_text" else (744, 338, 818, 482)
        mask = np.zeros(ink.shape, bool)
        mask[box[1] : box[3], box[0] : box[2]] = True
        audit["occluded_ink_fraction"] = float((mask & ink).sum() / ink.sum())
        ImageDraw.Draw(image).rectangle(box, fill="white")
        if profile == "glare_text" and audit["occluded_ink_fraction"] < 0.2:
            raise ValueError("glare label lacks reference occlusion")
        if profile == "blank_highlight" and audit["occluded_ink_fraction"] != 0:
            raise ValueError("blank highlight touched critical print")
    elif profile == "crop_bad":
        box = (120, 119, 730, 310)
        audit["removed_ink_fraction"] = float(
            1 - ink[box[1] : box[3], box[0] : box[2]].sum() / ink.sum()
        )
        if audit["removed_ink_fraction"] < 0.2:
            raise ValueError("crop label lacks missing print")
        image = image.crop(box)
    elif profile == "contrast_bad":
        alpha = float(rng.uniform(0.88, 0.92))
        image = Image.blend(image, Image.new("RGB", image.size, "white"), alpha)
        audit["contrast_retained"] = 1 - alpha
    elif profile == "blur_bad":
        audit["psf_sigma"] = float(rng.uniform(7, 9))
    return image, audit


def capture(card, rng, role, profile, sigma):
    width, height = (1180, 850) if role == "development" else (1420, 1020)
    if profile == "crop_bad":
        image = card.resize(
            (1800, round(1800 * card.height / card.width)), Image.Resampling.BICUBIC
        )
        return mark(image)
    yy, xx = np.mgrid[:height, :width]
    colour = rng.uniform(32, 140, 3)
    texture = 7 * np.sin(
        (xx + yy * 0.2) / (31 if role == "development" else 17)
    ) + 4 * np.cos((yy - xx * 0.3) / 45)
    background = (
        np.repeat(texture[:, :, None], 3, axis=2)
        + colour[None, None, :]
        + rng.normal(0, 1, (height, width, 3))
    )
    background = np.clip(background, 0, 255).astype(np.uint8)
    size = width * float(rng.uniform(0.70, 0.79))
    short = size * 540 / 856
    quad = np.float32(
        [
            [width / 2 - size / 2, height / 2 - short / 2],
            [width / 2 + size / 2, height / 2 - short / 2],
            [width / 2 + size / 2, height / 2 + short / 2],
            [width / 2 - size / 2, height / 2 + short / 2],
        ]
    )
    quad += rng.uniform(-size * 0.018, size * 0.018, (4, 2)).astype(np.float32)
    matrix = cv2.getPerspectiveTransform(
        np.float32([[0, 0], [855, 0], [855, 539], [0, 539]]), quad
    )
    if role == "development":
        warped = cv2.warpPerspective(np.asarray(card), matrix, (width, height))
        mask = (
            cv2.warpPerspective(
                np.ones((540, 856), np.uint8) * 255, matrix, (width, height)
            )
            > 127
        )
    else:
        inverse = np.linalg.inv(matrix)
        inverse /= inverse[2, 2]
        coeff = tuple(float(x) for x in inverse.flatten()[:8])
        warped = np.asarray(
            card.transform(
                (width, height),
                Image.Transform.PERSPECTIVE,
                coeff,
                Image.Resampling.BICUBIC,
            )
        )
        mask = (
            np.asarray(
                Image.new("L", (856, 540), 255).transform(
                    (width, height),
                    Image.Transform.PERSPECTIVE,
                    coeff,
                    Image.Resampling.NEAREST,
                )
            )
            > 127
        )
    result = background.astype(np.float32)
    result[mask] = warped[mask]
    if profile == "matte_bright":
        gain = float(rng.uniform(1.06, 1.13))
    elif profile == "matte_gradient":
        gain = 1 + float(rng.uniform(0.16, 0.24)) * (xx / width - 0.5)
        gain = gain[:, :, None]
    else:
        gain = 1 + float(rng.uniform(-0.035, 0.035)) * (xx / width - 0.5)
        gain = gain[:, :, None]
    result = np.clip(result * gain, 0, 255).astype(np.uint8)
    image = Image.fromarray(result)
    if profile == "blur_bad":
        image = image.filter(ImageFilter.GaussianBlur(sigma * size / 856))
    if profile == "jpeg_readable":
        import io

        buf = io.BytesIO()
        image.save(buf, "JPEG", quality=70 if role == "development" else 62)
        image = Image.open(io.BytesIO(buf.getvalue())).convert("RGB")
    return mark(image)


def build(role, out, source_root, plan_path, flow_freeze):
    plan = json.loads(plan_path.read_text())
    if role == "holdout":
        if flow_freeze is None:
            raise ValueError(
                "freeze the gate and evaluation protocol before holdout creation"
            )
        frozen = json.loads(flow_freeze.read_text())
        for path, sha in frozen["source_sha256"].items():
            if file_sha256(ROOT / path) != sha:
                raise ValueError("flow source changed after freeze")
        if frozen["data_plan_sha256"] != file_sha256(plan_path):
            raise ValueError("data plan changed")
    if out.exists():
        raise FileExistsError(out)
    out.mkdir(parents=True)
    (out / "images").mkdir()
    groups, seen_portraits, seen_hashes = exposure_catalogue()
    faces = [
        p
        for p in sorted((source_root / "raw/golden/sd-faces").glob("*.png"))
        if "sd:" + file_sha256(p) not in seen_portraits
    ]
    need = plan["development_document_groups"] + plan["holdout_document_groups"]
    if len(faces) < need:
        raise ValueError("not enough unexposed synthetic portraits")
    public = []
    chosen_portraits = set()
    for family in ["ALB", "CA"]:
        for row in json.loads(
            (ROOT / f"data/raw/document-type-extra/{family}.json").read_text()
        )["images"]:
            if (
                row["document_id"] in groups
                or row["portrait_id"] in seen_portraits
                or row["sha256"] in seen_hashes
                or row["portrait_id"] in chosen_portraits
            ):
                continue
            public.append({**row, "family": family})
            chosen_portraits.add(row["portrait_id"])
    if len(public) < sum(plan["fresh_public_mock_negatives"].values()):
        raise ValueError("not enough unexposed public documents")
    count = plan[f"{role}_document_groups"]
    offset = 0 if role == "development" else plan["development_document_groups"]
    rng = np.random.default_rng(plan[f"{role}_seed"])
    fonts = (
        [
            Path("/System/Library/Fonts/Supplemental/Arial.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"),
        ]
        if role == "development"
        else [
            Path("/System/Library/Fonts/Supplemental/Verdana.ttf"),
            Path("/System/Library/Fonts/Supplemental/Times New Roman.ttf"),
        ]
    )
    fonts = [p for p in fonts if p.is_file()]
    if not fonts:
        raise ValueError("pinned quality-data fonts are missing")
    rows = []

    def save(
        image,
        group,
        portrait,
        label,
        family,
        source,
        profile,
        validity,
        quality,
        audit,
        source_sha="",
    ):
        name = (
            hashlib.sha256(f"{group}:{label}:{profile}".encode()).hexdigest()[:24]
            + ".jpg"
        )
        path = out / "images" / name
        image.save(path, quality=92)
        if file_sha256(path) in seen_hashes:
            raise ValueError("fresh image overlaps old exposure")
        rows.append(
            {
                "path": "images/" + name,
                "sha256": file_sha256(path),
                "split": "val" if role == "development" else "test",
                "group": group,
                "portrait": portrait,
                "label": label,
                "family": family,
                "source": source,
                "profile": profile,
                "capture_validity": validity,
                "supported_quality": quality,
                "expected_action": "retake"
                if validity == "retake"
                else "unsupported"
                if label == "other_document"
                else "retake"
                if quality == "retake"
                else "ready",
                "reference_audit": json.dumps(audit, sort_keys=True),
                "source_sha256": source_sha,
                "watermarked": "true",
            }
        )

    for index in range(count):
        seed = plan[f"{role}_seed"] + index
        group = f"qgv5:{role}:{seed}"
        face = faces[offset + index] if index % 5 else None
        portrait = "sd:" + file_sha256(face) if face else ""
        font = fonts[index % len(fonts)]
        cards = {
            "specimen_front": render(
                generate_fields(random.Random(seed), date(2026, 12, 4)), face, font
            ),
            "specimen_back": _back(str(seed)),
            "other_document": negative(
                seed,
                face,
                ["loyalty", "student", "bank", "receipt"][index % 4]
                if role == "development"
                else ["boarding", "insurance", "access", "invoice"][index % 4],
                font,
            ),
        }
        for label, card in cards.items():
            for profile in plan["profiles"]:
                damaged, audit = damage(card, profile, rng)
                image = capture(damaged, rng, role, profile, audit["psf_sigma"])
                invalid = profile in {
                    "blur_bad",
                    "crop_bad",
                    "contrast_bad",
                    "glare_text",
                }
                quality_bad = profile in {"glare_text", "contrast_bad"}
                save(
                    image,
                    group,
                    portrait,
                    label,
                    "specimen"
                    if label != "other_document"
                    else (
                        "fresh-non-id-dev"
                        if role == "development"
                        else "fresh-non-id-holdout"
                    ),
                    "generated",
                    profile,
                    "retake" if invalid else "pass",
                    "not_applicable"
                    if label == "other_document"
                    else "retake"
                    if quality_bad or invalid
                    else "pass",
                    audit,
                )
        if (index + 1) % 8 == 0:
            print(  # noqa: T201 -- dataset build progress and manifest
                json.dumps({"role": role, "document_groups_built": index + 1}),
                flush=True,
            )
    pub_start = (
        0
        if role == "development"
        else plan["fresh_public_mock_negatives"]["development"]
    )
    for row in public[
        pub_start : pub_start + plan["fresh_public_mock_negatives"][role]
    ]:
        path = ROOT / "data/raw/document-type-extra" / row["path"]
        if file_sha256(path) != row["sha256"]:
            raise ValueError("public source changed")
        with Image.open(path) as opened:
            image = mark(opened.convert("RGB").resize((1100, 700)))
        save(
            image,
            row["document_id"],
            row["portrait_id"],
            "other_document",
            "IDNet-" + row["family"],
            "public_fresh",
            "public",
            "pass",
            "not_applicable",
            {
                "basis": "permitted public mock source; type known unsupported, detailed supported-card quality not applicable"
            },
            row["sha256"],
        )
    for index in range(plan["generic_invalid_frames"][role]):
        if index % 2:
            image = Image.fromarray(
                rng.integers(0, 256, (800, 1200, 3), dtype=np.uint8)
            )
        else:
            image = Image.new(
                "RGB", (1200, 800), tuple(int(x) for x in rng.integers(210, 256, 3))
            )
        save(
            mark(image),
            f"qgv5:{role}:invalid:{index}",
            "",
            "other_document",
            "no-document",
            "generated_invalid",
            "noise" if index % 2 else "empty",
            "retake",
            "not_applicable",
            {"basis": "no document: uniform blank or independent pixel noise"},
        )
    with (out / "manifest.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    lock = {
        "version": plan["version"],
        "role": role,
        "plan_sha256": file_sha256(plan_path),
        "manifest_sha256": file_sha256(out / "manifest.csv"),
        "count": len(rows),
        "document_groups": len({r["group"] for r in rows}),
        "fonts": {str(p): file_sha256(p) for p in fonts},
        "generator_sha256": file_sha256(Path(__file__)),
        "model_scored": False,
        "holdout_flow_freeze_sha256": file_sha256(flow_freeze) if flow_freeze else None,
        "label_audit": "causal reference masks/PSF; not derived from quality gate; no human or actual-device labels",
    }
    write_once(out / "dataset.json", json.dumps(lock, indent=2) + "\n")
    print(json.dumps(lock, indent=2), flush=True)  # noqa: T201 -- dataset manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--role", choices=["development", "holdout"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument(
        "--plan",
        type=Path,
        default=ROOT / "data/manifests/document-quality-v5-plan.json",
    )
    parser.add_argument("--flow-freeze", type=Path)
    args = parser.parse_args()
    build(args.role, args.out, args.source_root, args.plan, args.flow_freeze)
