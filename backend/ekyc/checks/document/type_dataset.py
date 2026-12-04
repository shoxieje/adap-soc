"""Frozen, portable DOC-1 data manifests and independence audits (no model calls)."""

import csv
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Sequence
from pathlib import Path, PurePosixPath
from typing import Any

from ekyc.io import file_sha256

LABELS = ("specimen_front", "specimen_back", "other_document")
FIELDS = (
    "path",
    "sha256",
    "label",
    "split",
    "group",
    "portrait",
    "family",
    "source",
    "profile",
    "quality",
    "source_sha256",
    "watermarked",
)


def audit_records(
    rows: Sequence[dict[str, str]],
    *,
    prior_groups: set[str] | None = None,
    prior_portraits: set[str] | None = None,
    prior_hashes: set[str] | None = None,
) -> dict[str, Any]:
    axes: dict[str, dict[str, set[str]]] = {
        key: defaultdict(set) for key in ("group", "portrait", "sha256")
    }
    paths: set[str] = set()
    for row in rows:
        path = PurePosixPath(row["path"])
        if path.is_absolute() or ".." in path.parts or "\\" in row["path"]:
            raise ValueError("asset path escapes dataset")
        if row["path"] in paths:
            raise ValueError("duplicate asset path")
        paths.add(row["path"])
        if row["label"] not in LABELS or row["split"] not in {"train", "val", "test"}:
            raise ValueError("unknown class or split")
        for key, values in axes.items():
            if row.get(key):
                values[row[key]].add(row["split"])
    for key, message in (
        ("group", "document group crosses splits"),
        ("portrait", "portrait crosses splits"),
        ("sha256", "image bytes cross splits"),
    ):
        if any(len(parts) > 1 for parts in axes[key].values()):
            raise ValueError(message)
    for row in rows:
        if row["split"] == "test" and (
            row["group"] in (prior_groups or set())
            or (row.get("portrait") and row["portrait"] in (prior_portraits or set()))
            or row["sha256"] in (prior_hashes or set())
            or row.get("source_sha256") in (prior_hashes or set())
        ):
            raise ValueError("test overlaps earlier DOC-1 development exposure")
    return {
        "counts": dict(sorted(Counter(r["split"] for r in rows).items())),
        "by_class": dict(
            sorted(Counter(f"{r['split']}/{r['label']}" for r in rows).items())
        ),
        "by_source": dict(
            sorted(Counter(f"{r['split']}/{r['source']}" for r in rows).items())
        ),
        "by_profile": dict(
            sorted(Counter(f"{r['split']}/{r['profile']}" for r in rows).items())
        ),
        "documents": {
            part: len({r["group"] for r in rows if r["split"] == part})
            for part in ("train", "val", "test")
        },
        "document_overlap": 0,
        "portrait_overlap": 0,
        "exact_image_overlap": 0,
        "prior_test_exposure_overlap": 0,
    }


def load_development(
    manifest: Path, root: Path
) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """A trainer accepts only train/val rows, with frozen manifest and image checksums."""
    lock = json.loads((root / "dataset.json").read_text())
    if file_sha256(manifest) != lock["development_manifest_sha256"]:
        raise ValueError("development manifest checksum mismatch")
    with manifest.open(newline="") as f:
        rows = list(csv.DictReader(f))
    if any(r["split"] == "test" for r in rows):
        raise ValueError("test records are forbidden in a training manifest")
    audit_records(rows)
    for row in rows:
        path = (root / row["path"]).resolve()
        if (
            not path.is_relative_to(root.resolve())
            or file_sha256(path) != row["sha256"]
        ):
            raise ValueError("dataset asset checksum/path mismatch")
    train = [r for r in rows if r["split"] == "train" and r.get("quality") == "pass"]
    val = [r for r in rows if r["split"] == "val" and r.get("quality") == "pass"]
    for part in (train, val):
        if {r["label"] for r in part} != set(LABELS):
            raise ValueError("each development split needs every class")
    return train, val


def records_digest(rows: Sequence[dict[str, str]]) -> str:
    return hashlib.sha256(
        json.dumps(list(rows), sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
