"""Evaluation math uses worked examples, never a trained model or private dataset."""

from pathlib import Path

import numpy as np
import pytest

from ekyc.eval.metrics import bootstrap_document_rows


def test_document_bootstrap_keeps_every_capture_of_a_document_together() -> None:
    groups = np.array(["a", "a", "b", "c", "c", "c"])
    draws = list(bootstrap_document_rows(groups, seed=7, resamples=30))
    assert len(draws) == 30
    for rows in draws:
        counts = np.bincount(rows, minlength=6)
        assert counts[0] == counts[1]
        assert counts[3] == counts[4] == counts[5]
        assert counts[0] + counts[2] + counts[3] == 3
    assert any(len(rows) != 6 for rows in draws)
    repeated = list(bootstrap_document_rows(groups, seed=7, resamples=30))
    assert all(np.array_equal(a, b) for a, b in zip(draws, repeated, strict=True))


def test_document_rates_separate_abstention_support_errors_and_quality() -> None:
    from ekyc.checks.document.type_evaluation import Observation, document_rates

    rows = [
        Observation(0, 0, 0.99, "a", "pass", "pass", "ready"),
        Observation(0, 2, 0.99, "b", "pass", "pass", "unsupported"),
        Observation(1, 0, 0.99, "c", "pass", "pass", "retake"),
        Observation(1, 1, 0.50, "d", "retake", "fail", "retake"),
        Observation(2, 0, 0.99, "e", "retake", "pass", "ready"),
        Observation(2, 2, 0.99, "f", "pass", "pass", "unsupported"),
    ]
    result = document_rates(rows, threshold=0.902)
    assert result["top1_accuracy"] == {"numerator": 3, "denominator": 6, "rate": 0.5}
    assert result["confidence_coverage"]["rate"] == 5 / 6
    assert result["confident_error_rate"]["rate"] == 3 / 5
    assert result["unsupported_false_support_rate"]["rate"] == 0.5
    assert result["supported_wrong_side_rate"]["rate"] == 0.25
    assert result["supported_false_unsupported_rate"]["rate"] == 0.25
    assert result["quality_challenge_recall"]["rate"] == 0.5
    assert result["quality_challenge_unsafe_ready"]["rate"] == 0.5
    assert result["supported_ready_rate"]["rate"] == 0.25


def test_empty_or_absent_denominators_are_not_reported_as_zero_error() -> None:
    from ekyc.checks.document.type_evaluation import (
        Observation,
        document_rates,
        document_summary,
    )

    empty = document_summary([], threshold=0.902, seed=7, resamples=10)
    assert empty["count"] == 0
    rates = document_rates(
        [Observation(0, 0, 0.5, "a", "pass", "pass", "uncertain")], threshold=0.902
    )
    assert rates["confidence_coverage"]["rate"] == 0
    assert rates["confident_error_rate"]["rate"] is None
    assert rates["unsupported_false_support_rate"]["rate"] is None


def test_test_archive_is_refused_before_opening_unless_run_is_nominated(
    tmp_path: Path,
) -> None:
    from ekyc.checks.document.type_evaluation import load_test_manifest

    registry = tmp_path / "models.yaml"
    registry.write_text(
        f"DOC-1:\n  run: r03\n  stage: candidate\n  files:\n    model.onnx: {'a' * 64}\n"
    )
    with pytest.raises(ValueError, match="sealed test splits"):
        load_test_manifest(
            tmp_path / "does-not-exist.zip",
            archive_sha256="b" * 64,
            lock={},
            registry=registry,
            run="r03",
        )


def test_frozen_test_manifest_is_verified_and_tampering_is_rejected(
    tmp_path: Path,
) -> None:
    import csv
    import hashlib
    import io
    import json
    import zipfile

    from ekyc.checks.document.type_dataset import FIELDS, records_digest
    from ekyc.checks.document.type_evaluation import load_test_manifest
    from ekyc.io import file_sha256

    registry = tmp_path / "models.yaml"
    registry.write_text(
        f"DOC-1:\n  run: r03\n  stage: active\n  files:\n    model.onnx: {'a' * 64}\n"
    )
    row = dict.fromkeys(FIELDS, "")
    row.update(
        path="images/test/synthetic.jpg",
        label="other_document",
        split="test",
        group="synthetic-unit",
        source="generated",
        quality="pass",
        sha256=hashlib.sha256(b"synthetic").hexdigest(),
    )
    stream = io.StringIO()
    writer = csv.DictWriter(stream, fieldnames=FIELDS)
    writer.writeheader()
    writer.writerow(row)
    manifest = stream.getvalue().encode()
    lock = {
        "test_manifest_sha256": hashlib.sha256(manifest).hexdigest(),
        "test_records_sha256": records_digest([row]),
        "audit": {"counts": {"test": 1}},
    }
    archive = tmp_path / "test.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.writestr("dataset.json", json.dumps(lock))
        bundle.writestr("test.csv", manifest)
        bundle.writestr("SOURCES.md", "synthetic fixture")
        bundle.writestr(row["path"], b"synthetic")
    assert load_test_manifest(
        archive,
        archive_sha256=file_sha256(archive),
        lock=lock,
        registry=registry,
        run="r03",
    ) == [row]
    with pytest.raises(ValueError, match="archive checksum"):
        load_test_manifest(
            archive, archive_sha256="0" * 64, lock=lock, registry=registry, run="r03"
        )
    with zipfile.ZipFile(tmp_path / "tampered.zip", "w") as bundle:
        bundle.writestr("dataset.json", json.dumps(lock))
        bundle.writestr("test.csv", manifest + b"changed")
    changed = tmp_path / "tampered.zip"
    with pytest.raises(ValueError, match="manifest checksum"):
        load_test_manifest(
            changed,
            archive_sha256=file_sha256(changed),
            lock=lock,
            registry=registry,
            run="r03",
        )
