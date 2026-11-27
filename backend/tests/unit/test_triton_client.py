"""Unit tests for `ekyc.checks.triton_client` toggle and BLS check proxy."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime

import numpy as np
import pytest

from ekyc.checks.triton_client import (
    TritonPipelineResult,
    build_triton_checks,
    inference_backend,
)
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.policy.thresholds import load_thresholds
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore


class _MemoryStore(ImageStore):
    def __init__(self) -> None:
        self._blobs: dict[str, bytes] = {}

    def put(self, ref: str, data: bytes) -> None:
        self._blobs[ref] = data

    def get(self, ref: str) -> bytes:
        return self._blobs[ref]


class _MemorySink:
    def __init__(self) -> None:
        self.saved: list[tuple[str, str, dict[str, str], dict[str, float]]] = []

    def save(
        self,
        *,
        case_id: str,
        capture_id: str,
        fields: Mapping[str, str],
        confidences: Mapping[str, float],
    ) -> None:
        self.saved.append((case_id, capture_id, dict(fields), dict(confidences)))


def _make_check_result(name: str, status: str = "pass") -> CheckResult:
    return CheckResult(
        check=name,
        score=0.95 if status == "pass" else 0.1,
        direction="higher_is_safer",
        threshold=0.5,
        grey_zone=None,
        status=status,  # type: ignore[arg-type]
        reasons=[] if status == "pass" else ["CARD_BLURRED"],
        evidence={},
        model_version="triton-test",
        latency_ms=12,
        timings_ms={},
    )


class _FakeTritonClient:
    def __init__(self, result: TritonPipelineResult) -> None:
        self.result = result
        self.calls: int = 0

    def verify(
        self,
        card_front: bytes,
        *,
        card_back: bytes | None = None,
        still_image: bytes | None = None,
        liveness_frames: Sequence[bytes] | None = None,
        liveness_t_ms: Sequence[int] | None = None,
        challenge: Sequence[str] | None = None,
        as_of: date | None = None,
        thresholds: object = None,
    ) -> TritonPipelineResult:
        _ = (
            card_front,
            card_back,
            still_image,
            liveness_frames,
            liveness_t_ms,
            challenge,
            as_of,
            thresholds,
        )
        self.calls += 1
        return self.result


def _seed_store(store: _MemoryStore) -> dict[str, str]:
    store.put("img-front", b"front-jpeg")
    front_id = new_capture_id()
    save_capture(
        store,
        CardCapture(
            capture_id=front_id,
            side="front",
            image="img-front",
            mime="image/jpeg",
            width=800,
            height=500,
            captured_at=datetime(2026, 11, 26, tzinfo=UTC),
        ),
    )
    store.put("img-still", b"still-jpeg")
    store.put("img-f0", b"frame-0")
    live_id = new_capture_id()
    save_capture(
        store,
        LivenessCapture(
            capture_id=live_id,
            session_nonce="nonce",
            challenge=["straight"],
            still="img-still",
            frames=[LivenessFrame(t_ms=0, image="img-f0")],
            decode_fps=10,
            duration_ms=500,
            width=640,
            height=480,
        ),
    )
    return {"card_front": front_id, "liveness_capture": live_id}


def test_inference_backend_env_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("EKYC_INFERENCE_BACKEND", raising=False)
    assert inference_backend() == "local"

    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "triton")
    assert inference_backend() == "triton"

    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "LOCAL")
    assert inference_backend() == "local"

    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "invalid")
    with pytest.raises(ValueError, match="Unsupported EKYC_INFERENCE_BACKEND"):
        inference_backend()


def test_build_triton_checks_calls_pipeline_once_and_saves_ocr() -> None:
    store = _MemoryStore()
    refs = _seed_store(store)
    sink = _MemorySink()
    th = load_thresholds()

    fake_result = TritonPipelineResult(
        early_exit=False,
        models_invoked=["quality", "ocr_det", "ocr_rec", "rules", "forgery"],
        checks={
            name: _make_check_result(name)
            for name in (
                "quality_gate",
                "ocr",
                "cccd_rules",
                "forgery",
                "face_match",
                "liveness",
                "deepfake",
            )
        },
        ocr_fields={"id_number": "001099012345"},
        ocr_confidences={"id_number": 0.99},
        still_embedding=np.zeros(512, dtype=np.float32),
        latency_ms=42,
    )
    fake_client = _FakeTritonClient(fake_result)

    proxies = build_triton_checks(
        th,
        card_field_sink=sink,
        store=lambda: store,
        client_factory=lambda: fake_client,  # type: ignore[arg-type, return-value]
    )
    inp = CheckInput(subject_id="case-1", as_of=date(2026, 11, 26), refs=refs)

    for name, check in proxies.items():
        res = check.run(inp, th.checks[name])
        assert res.status == "pass"

    assert fake_client.calls == 1
    assert len(sink.saved) == 1
    assert sink.saved[0][2] == {"id_number": "001099012345"}


def test_build_triton_checks_early_exit_marks_downstream_skipped() -> None:
    store = _MemoryStore()
    refs = _seed_store(store)
    th = load_thresholds()

    fake_result = TritonPipelineResult(
        early_exit=True,
        models_invoked=["quality"],
        checks={"quality_gate": _make_check_result("quality_gate", status="fail")},
        ocr_fields={},
        ocr_confidences={},
        still_embedding=None,
        latency_ms=15,
    )
    fake_client = _FakeTritonClient(fake_result)
    proxies = build_triton_checks(
        th,
        store=lambda: store,
        client_factory=lambda: fake_client,  # type: ignore[arg-type, return-value]
    )
    inp = CheckInput(subject_id="case-2", as_of=date(2026, 11, 26), refs=refs)

    q_res = proxies["quality_gate"].run(inp, th.checks["quality_gate"])
    ocr_res = proxies["ocr"].run(inp, th.checks["ocr"])

    assert q_res.status == "fail"
    assert ocr_res.status == "error"
    assert ocr_res.reasons == ["SKIPPED_AFTER_QUALITY_FAIL"]
    assert fake_client.calls == 1
