"""gRPC client and check proxies for the Triton `ekyc_pipeline` BLS orchestrator.

Respects the separation boundary (S-13): lives in `ekyc.checks`, never imports
`ekyc.agent`, `ekyc.policy`, `ekyc.hitl`, or `ekyc.contracts.decision`.
`tritonclient.grpc` is loaded lazily so unit tests and CI without Triton client
dependencies continue to type-check and run cleanly.
"""

from __future__ import annotations

import importlib
import json
import os
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import numpy as np

from ekyc.checks.base import Check, check_result
from ekyc.checks.document.ocr import CardFieldSink
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold, Thresholds
from ekyc.storage.captures import load_card, load_liveness
from ekyc.storage.store import ImageStore, StoreError, open_store
from ekyc.timing import Timer

DEFAULT_TRITON_GRPC_URL = "localhost:8001"
TRITON_CHECK_NUMBERS: dict[str, int] = {
    "quality_gate": 1,
    "ocr": 2,
    "cccd_rules": 3,
    "forgery": 4,
    "face_match": 5,
    "liveness": 6,
    "deepfake": 7,
}


def inference_backend() -> Literal["local", "triton"]:
    """Read `EKYC_INFERENCE_BACKEND` (`local` default, or `triton`)."""
    raw = os.environ.get("EKYC_INFERENCE_BACKEND", "local").strip().lower()
    if not raw or raw == "local":
        return "local"
    if raw == "triton":
        return "triton"
    raise ValueError(
        f"Unsupported EKYC_INFERENCE_BACKEND={raw!r}; expected 'local' or 'triton'"
    )


@dataclass(frozen=True)
class TritonPipelineResult:
    """Structured response from one `ekyc_pipeline` gRPC call."""

    early_exit: bool
    models_invoked: list[str]
    checks: dict[str, CheckResult]
    ocr_fields: dict[str, str]
    ocr_confidences: dict[str, float]
    still_embedding: np.ndarray | None
    latency_ms: int


def thresholds_to_dict(thresholds: Thresholds) -> dict[str, dict[str, Any]]:
    """Serialize `Thresholds.checks` into plain JSON-compatible dicts for Triton."""
    return {
        name: {
            "direction": cfg.direction,
            "threshold": cfg.threshold,
            "grey_zone": list(cfg.grey_zone) if cfg.grey_zone is not None else None,
            "hard_threshold": cfg.hard_threshold,
        }
        for name, cfg in thresholds.checks.items()
    }


def _decode_bytes_scalar(arr: np.ndarray) -> str:
    val = arr.reshape(-1)[0]
    if isinstance(val, (bytes, bytearray, np.bytes_)):
        return bytes(val).decode("utf-8")
    return str(val)


def _grpc_module() -> Any:
    return importlib.import_module("tritonclient.grpc")


class TritonEkycClient:
    """Thin gRPC client for `ekyc_pipeline` on NVIDIA Triton Inference Server."""

    def __init__(
        self, url: str | None = None, *, model_name: str = "ekyc_pipeline"
    ) -> None:
        self.url = url or os.environ.get("TRITON_GRPC_URL", DEFAULT_TRITON_GRPC_URL)
        self.model_name = model_name
        self._grpc = _grpc_module()
        self._client = self._grpc.InferenceServerClient(url=self.url)

    def is_ready(self, model_name: str | None = None) -> bool:
        target = model_name or self.model_name
        return bool(
            self._client.is_server_ready() and self._client.is_model_ready(target)
        )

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
        thresholds: Thresholds | None = None,
    ) -> TritonPipelineResult:
        """Execute the full eKYC pipeline inside Triton BLS in one gRPC round-trip."""
        grpc = self._grpc
        inputs: list[Any] = []

        def _add_str(name: str, values: list[bytes]) -> None:
            tensor = grpc.InferInput(name, [len(values)], "BYTES")
            tensor.set_data_from_numpy(np.array(values, dtype=np.object_))
            inputs.append(tensor)

        _add_str("card_front", [card_front])
        if card_back:
            _add_str("card_back", [card_back])
        if still_image:
            _add_str("still_image", [still_image])
        if liveness_frames:
            frame_list = list(liveness_frames)
            _add_str("liveness_frames", frame_list)
            t_ms = (
                list(liveness_t_ms)
                if liveness_t_ms is not None
                else [i * 100 for i in range(len(frame_list))]
            )
            t_tensor = grpc.InferInput("liveness_t_ms", [len(t_ms)], "INT64")
            t_tensor.set_data_from_numpy(np.array(t_ms, dtype=np.int64))
            inputs.append(t_tensor)
        if challenge is not None:
            _add_str("challenge_json", [json.dumps(list(challenge)).encode("utf-8")])
        if as_of is not None:
            _add_str("as_of", [as_of.isoformat().encode("utf-8")])
        if thresholds is not None:
            payload = thresholds_to_dict(thresholds)
            _add_str("thresholds_json", [json.dumps(payload).encode("utf-8")])

        outputs = [
            grpc.InferRequestedOutput("early_exit"),
            grpc.InferRequestedOutput("models_invoked_json"),
            grpc.InferRequestedOutput("results_json"),
            grpc.InferRequestedOutput("ocr_fields_json"),
            grpc.InferRequestedOutput("still_embedding"),
            grpc.InferRequestedOutput("has_still_embedding"),
        ]

        t0 = time.perf_counter()
        res = self._client.infer(
            model_name=self.model_name, inputs=inputs, outputs=outputs
        )
        latency_ms = round((time.perf_counter() - t0) * 1000)

        early_exit = bool(res.as_numpy("early_exit").reshape(-1)[0])
        models_invoked = list(
            json.loads(_decode_bytes_scalar(res.as_numpy("models_invoked_json")))
        )
        raw_results: dict[str, Any] = json.loads(
            _decode_bytes_scalar(res.as_numpy("results_json"))
        )
        checks = {
            name: CheckResult.model_validate(payload)
            for name, payload in raw_results.items()
        }
        ocr_payload: dict[str, Any] = json.loads(
            _decode_bytes_scalar(res.as_numpy("ocr_fields_json"))
        )
        ocr_fields = {
            str(k): str(v) for k, v in dict(ocr_payload.get("fields", {})).items()
        }
        ocr_confidences = {
            str(k): float(v)
            for k, v in dict(ocr_payload.get("confidences", {})).items()
        }
        has_emb = bool(res.as_numpy("has_still_embedding").reshape(-1)[0])
        still_embedding = (
            np.asarray(res.as_numpy("still_embedding"), dtype=np.float32).reshape(512)
            if has_emb
            else None
        )

        return TritonPipelineResult(
            early_exit=early_exit,
            models_invoked=models_invoked,
            checks=checks,
            ocr_fields=ocr_fields,
            ocr_confidences=ocr_confidences,
            still_embedding=still_embedding,
            latency_ms=latency_ms,
        )


class _TritonCaseSession:
    """Runs `ekyc_pipeline` once per onboarding run and shares results across checks."""

    def __init__(
        self,
        thresholds: Thresholds,
        *,
        card_field_sink: CardFieldSink | None,
        store: Callable[[], ImageStore],
        client_factory: Callable[[], TritonEkycClient],
    ) -> None:
        self._thresholds = thresholds
        self._card_field_sink = card_field_sink
        self._store = store
        self._client_factory = client_factory
        self._lock = threading.Lock()
        self._result: TritonPipelineResult | None = None
        self._error_code: str | None = None

    def get_check_result(
        self, name: str, inp: CheckInput, cfg: CheckThreshold
    ) -> CheckResult:
        with self._lock:
            if self._result is None and self._error_code is None:
                self._execute(inp)

        if self._error_code is not None:
            return check_result(
                name,
                cfg,
                Timer(),
                status="error",
                score=None,
                reasons=[self._error_code],
                evidence={},
                model_version="triton-bls",
            )

        assert self._result is not None
        if name in self._result.checks:
            return self._result.checks[name]

        reason = (
            "SKIPPED_AFTER_QUALITY_FAIL" if self._result.early_exit else "MISSING_INPUT"
        )
        return check_result(
            name,
            cfg,
            Timer(),
            status="error",
            score=None,
            reasons=[reason],
            evidence={},
            model_version="triton-bls",
        )

    def _execute(self, inp: CheckInput) -> None:
        front_id = inp.refs.get("card_front")
        if front_id is None:
            self._error_code = "MISSING_INPUT"
            return

        back_id = inp.refs.get("card_back")
        clip_id = inp.refs.get("liveness_capture")

        try:
            store = self._store()
            front_bytes = store.get(load_card(store, front_id).image)
            back_bytes = (
                store.get(load_card(store, back_id).image)
                if back_id is not None
                else None
            )
            still_bytes: bytes | None = None
            frame_bytes: list[bytes] | None = None
            frame_t_ms: list[int] | None = None
            challenge: list[str] | None = None
            if clip_id is not None:
                cap = load_liveness(store, clip_id)
                still_bytes = store.get(cap.still)
                frame_bytes = [store.get(fr.image) for fr in cap.frames]
                frame_t_ms = [fr.t_ms for fr in cap.frames]
                challenge = list(cap.challenge)
        except StoreError, ValueError:
            self._error_code = "IMAGE_UNREADABLE"
            return

        client = self._client_factory()
        res = client.verify(
            front_bytes,
            card_back=back_bytes,
            still_image=still_bytes,
            liveness_frames=frame_bytes,
            liveness_t_ms=frame_t_ms,
            challenge=challenge,
            as_of=inp.as_of,
            thresholds=self._thresholds,
        )
        if res.ocr_fields and self._card_field_sink is not None:
            self._card_field_sink.save(
                case_id=inp.subject_id,
                capture_id=front_id,
                fields=res.ocr_fields,
                confidences=res.ocr_confidences,
            )
        self._result = res


class _TritonCheckProxy:
    """Adapter exposing one check from a shared `_TritonCaseSession`."""

    def __init__(self, name: str, number: int, session: _TritonCaseSession) -> None:
        self.name = name
        self.number = number
        self._session = session

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        return self._session.get_check_result(self.name, inp, cfg)


def build_triton_checks(
    thresholds: Thresholds,
    *,
    card_field_sink: CardFieldSink | None = None,
    url: str | None = None,
    store: Callable[[], ImageStore] = open_store,
    client_factory: Callable[[], TritonEkycClient] | None = None,
) -> dict[str, Check]:
    """Build check proxies (#1-#7) backed by a single Triton `ekyc_pipeline` call."""
    factory = client_factory or (lambda: TritonEkycClient(url=url))
    session = _TritonCaseSession(
        thresholds,
        card_field_sink=card_field_sink,
        store=store,
        client_factory=factory,
    )
    return {
        name: _TritonCheckProxy(name, number, session)
        for name, number in TRITON_CHECK_NUMBERS.items()
    }
