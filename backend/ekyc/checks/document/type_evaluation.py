"""DOC-1 evaluation counts and grouped uncertainty; no fitting or operating-point search."""

import csv
import hashlib
import io
import json
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypedDict

import numpy as np

from ekyc.checks.document.type_dataset import audit_records, records_digest
from ekyc.eval.metrics import bootstrap_document_rows
from ekyc.io import file_sha256
from ekyc.registry import require_active_for_test


def load_test_manifest(
    archive: Path,
    *,
    archive_sha256: str,
    lock: dict[str, Any],
    registry: Path,
    run: str,
) -> list[dict[str, str]]:
    """Guard access before opening the sealed archive; no image decoding or inference."""
    require_active_for_test("DOC-1", run, path=registry)
    if file_sha256(archive) != archive_sha256:
        raise ValueError("test archive checksum mismatch")
    with zipfile.ZipFile(archive) as bundle:
        if json.loads(bundle.read("dataset.json")) != lock:
            raise ValueError("test dataset lock mismatch")
        manifest = bundle.read("test.csv")
        if hashlib.sha256(manifest).hexdigest() != lock["test_manifest_sha256"]:
            raise ValueError("test manifest checksum mismatch")
        rows = list(csv.DictReader(io.StringIO(manifest.decode())))
        if not rows or any(
            r["split"] != "test" or r["quality"] not in {"pass", "retake"} for r in rows
        ):
            raise ValueError("test archive must contain only frozen test rows")
        audit_records(rows)
        if (
            len(rows) != lock["audit"]["counts"]["test"]
            or records_digest(rows) != lock["test_records_sha256"]
        ):
            raise ValueError("test records mismatch")
        names = [i.filename for i in bundle.infolist()]
        expected = {
            "dataset.json",
            "test.csv",
            "SOURCES.md",
            *(r["path"] for r in rows),
        }
        if (
            len(names) != len(set(names))
            or set(names) != expected
            or any(
                i.is_dir() or stat.S_ISLNK(i.external_attr >> 16)
                for i in bundle.infolist()
            )
        ):
            raise ValueError("unexpected or unsafe test archive members")
    return rows


@dataclass(frozen=True)
class Observation:
    expected: int
    predicted: int
    confidence: float
    group: str
    quality_expected: str
    quality_status: str
    action: str


class Rate(TypedDict):
    numerator: int
    denominator: int
    rate: float | None


def document_rates(rows: list[Observation], *, threshold: float) -> dict[str, Rate]:
    y = np.asarray([r.expected for r in rows], dtype=np.int64)
    p = np.asarray([r.predicted for r in rows], dtype=np.int64)
    confidence = np.asarray([r.confidence for r in rows], dtype=np.float64)
    if (
        not 0.8 <= threshold <= 1
        or not np.isfinite(confidence).all()
        or np.any((confidence < 0) | (confidence > 1))
        or np.any((y < 0) | (y > 2) | (p < 0) | (p > 2))
    ):
        raise ValueError("invalid document evaluation inputs")
    selected = confidence >= threshold
    supported, other = y != 2, y == 2
    quality_pass = np.asarray([r.quality_status == "pass" for r in rows], dtype=bool)
    quality_bad = np.asarray(
        [r.quality_status in {"fail", "upload_rejected"} for r in rows], dtype=bool
    )
    challenge = np.asarray([r.quality_expected == "retake" for r in rows], dtype=bool)
    ready = np.asarray([r.action == "ready" for r in rows], dtype=bool)
    all_rows = np.ones(len(rows), dtype=bool)

    def rate(event: np.ndarray, denominator: np.ndarray) -> Rate:
        n, d = int((event & denominator).sum()), int(denominator.sum())
        return {"numerator": n, "denominator": d, "rate": n / d if d else None}

    return {
        "top1_accuracy": rate(p == y, all_rows),
        "confidence_coverage": rate(selected, all_rows),
        "confident_error_rate": rate(p != y, selected),
        "unsupported_false_support_rate": rate(selected & (p != 2), other),
        "post_quality_false_support_any_side": rate(
            quality_pass & selected & (p != 2), other
        ),
        "supported_wrong_side_rate": rate(selected & (p != 2) & (p != y), supported),
        "supported_false_unsupported_rate": rate(selected & (p == 2), supported),
        "supported_ready_rate": rate(ready, supported),
        "unsupported_false_ready_rate": rate(ready, other),
        "quality_retake_rate": rate(quality_bad, all_rows),
        "nominal_usable_quality_retake_rate": rate(quality_bad, ~challenge),
        "quality_challenge_recall": rate(quality_bad, challenge),
        "quality_challenge_false_pass": rate(quality_pass, challenge),
        "quality_challenge_unsafe_ready": rate(ready, challenge),
        "uncertain_route_rate": rate(
            np.asarray([r.action == "uncertain" for r in rows], dtype=bool), all_rows
        ),
        "unavailable_rate": rate(
            np.asarray([r.action == "unavailable" for r in rows], dtype=bool), all_rows
        ),
    }


def document_summary(
    rows: list[Observation], *, threshold: float, seed: int, resamples: int
) -> dict[str, object]:
    """Percentile intervals resample complete documents, including mixed-label groups."""
    point = document_rates(rows, threshold=threshold)
    if not rows:
        return {
            "count": 0,
            "document_groups": 0,
            "rates": point,
            "confusion": [[0] * 3 for _ in range(3)],
        }
    draws: dict[str, list[float]] = {key: [] for key in point}
    for indices in bootstrap_document_rows(
        [r.group for r in rows], seed=seed, resamples=resamples
    ):
        sample = document_rates([rows[int(i)] for i in indices], threshold=threshold)
        for key, value in sample.items():
            if value["rate"] is not None:
                draws[key].append(value["rate"])
    rates = {
        key: {
            **value,
            "ci95": np.quantile(draws[key], [0.025, 0.975]).tolist()
            if draws[key]
            else None,
        }
        for key, value in point.items()
    }
    confusion = [
        [sum(r.expected == i and r.predicted == j for r in rows) for j in range(3)]
        for i in range(3)
    ]
    return {
        "count": len(rows),
        "document_groups": len({r.group for r in rows}),
        "rates": rates,
        "confusion": confusion,
    }
