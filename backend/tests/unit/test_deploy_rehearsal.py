"""Release rehearsal accepts safe gated runs and rejects bypassed admission."""

import importlib.util
from pathlib import Path

import pytest

from app.models import CheckRun

ROOT = Path(__file__).resolve().parents[3]
spec = importlib.util.spec_from_file_location(
    "deploy_rehearsal", ROOT / "deploy/rehearse.py"
)
assert spec is not None and spec.loader is not None
rehearsal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rehearsal)

CHECKS = (
    "capture_quality",
    "document_type",
    "quality_gate",
    "ocr",
    "cccd_rules",
    "forgery",
    "blacklist",
    "face_match",
    "liveness",
    "deepfake",
    "duplicate_face",
    "attempt_pattern",
)


def run(name: str, status: str = "pass") -> CheckRun:
    return CheckRun(
        case_id="synthetic-rehearsal",
        source="synthetic",
        trace_id="0" * 32,
        check_name=name,
        input_refs={},
        input_hash="0" * 64,
        status=status,
        direction="higher_is_safer",
        reasons=[],
        evidence={},
        model_version="synthetic-test",
        latency_ms=1,
        timings_ms={},
        cold_start=False,
        content_hash="0" * 64,
    )


def test_rehearsal_accepts_the_complete_twelve_check_flow() -> None:
    assert (
        rehearsal.verify_checks([run(name) for name in CHECKS], ["synthetic-rehearsal"])
        == []
    )


def test_rehearsal_accepts_unsupported_documents_stopping_before_identity_checks() -> (
    None
):
    rows = [run("capture_quality"), run("document_type", "fail")]
    assert rehearsal.verify_checks(rows, ["synthetic-rehearsal"]) == []


def test_rehearsal_rejects_identity_checks_after_failed_admission() -> None:
    rows = [run("capture_quality"), run("document_type", "fail"), run("ocr")]
    with pytest.raises(AssertionError, match="admission bypass"):
        rehearsal.verify_checks(rows, ["synthetic-rehearsal"])


def test_rehearsal_rejects_identity_checks_before_admission() -> None:
    rows = [run("ocr"), *[run(name) for name in CHECKS if name != "ocr"]]
    with pytest.raises(AssertionError, match="gate order"):
        rehearsal.verify_checks(rows, ["synthetic-rehearsal"])
