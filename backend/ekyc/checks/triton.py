"""The pinned ONNX models served by NVIDIA Triton instead of in-process
(`EKYC_INFERENCE_BACKEND=triton`; `local`, the default, is onnxruntime in the worker).

Only the model call moves. `onnx_session` (`person/faces.py`) returns a `TritonSession` in
place of an `ort.InferenceSession`, and the checks call it the same way
(`get_inputs()[0].name`, `run(None, feeds)`): their pre- and post-processing, scores,
statuses and `model_version` are the same code on both backends.

The worker still checks its own pinned file (`PinnedModel.get`), and the Triton model is
named after that file's SHA-256 (`triton_name`). `scripts/prepare_triton_models.py` names
every model it serves from the hash it verified, so a worker pinned to another run asks for a
model Triton does not have and gets TRITON_MODEL_MISSING, never a result from another file.
Triton down, slow (past `TIMEOUT_S`) or failing is TRITON_UNAVAILABLE. Both are a
`CheckFailure`: the check returns `error` and the case goes to review.
"""

import atexit
import os
import re
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import numpy as np
from tritonclient.grpc import (
    InferenceServerClient,
    InferInput,
    InferRequestedOutput,
)
from tritonclient.utils import InferenceServerException, np_to_triton_dtype

from ekyc.checks.base import CheckFailure
from ekyc.io import file_sha256

DEFAULT_URL = (
    "localhost:8001"  # `uv run` on the host; the compose worker uses triton:8001
)
# One gRPC call. The slowest model on CPU (the deepfake ViT) answers in well under a second;
# a call past this is a server that is stuck, not busy.
TIMEOUT_S = 10.0


_clients: dict[str, InferenceServerClient] = {}
_clients_lock = threading.Lock()


def shared_client(url: str) -> InferenceServerClient:
    """One gRPC channel per server for every model (the client is thread-safe)."""
    with _clients_lock:
        if url not in _clients:
            _clients[url] = InferenceServerClient(url)
        return _clients[url]


@atexit.register
def _close_clients() -> None:  # before gRPC itself is torn down at interpreter exit
    with _clients_lock:
        for client in _clients.values():
            client.close()
        _clients.clear()


def inference_backend() -> Literal["local", "triton"]:
    raw = os.environ.get("EKYC_INFERENCE_BACKEND", "").strip().lower() or "local"
    if raw not in ("local", "triton"):
        raise ValueError(f"EKYC_INFERENCE_BACKEND must be local or triton, not {raw!r}")
    return "triton" if raw == "triton" else "local"


def triton_name(model_id: str, filename: str, sha256: str) -> str:
    """e.g. `FRG-1-model-081894764f08`: the pinned file and the first 12 hex of its hash."""
    base = re.sub(r"[^A-Za-z0-9_-]", "_", f"{model_id}-{Path(filename).stem}")
    return f"{base}-{sha256[:12]}"


@dataclass(frozen=True)
class TensorArg:
    """What the checks read from `get_inputs()`: the tensor's name."""

    name: str


class TritonSession:
    """One Triton model behind the part of `ort.InferenceSession` the checks use.

    The model's inputs and outputs are asked for on the first call and kept once the answer
    arrives. Outputs come back in the model's order (SCRFD's decoding depends on it).
    """

    def __init__(self, name: str, client: Any) -> None:
        self.name = name
        self._client = client
        self._lock = threading.Lock()
        # (inputs, outputs), set once in one assignment, so a reader sees both or neither
        self._meta: tuple[list[TensorArg], list[str]] | None = None

    @classmethod
    def for_file(cls, path: Path) -> TritonSession:
        """The model for `weights_dir()/<model_id>/<run>/<filename>`, already hash-checked.

        The file is hashed again here for its name: the loader gets only the path, and it runs
        once per model and process (about 0.3 s for all of them at a cold start)."""
        return cls(
            triton_name(path.parent.parent.name, path.name, file_sha256(path)),
            shared_client(os.environ.get("TRITON_GRPC_URL") or DEFAULT_URL),
        )

    def get_inputs(self) -> list[TensorArg]:
        return list(self._metadata()[0])

    def run(
        self, output_names: Sequence[str] | None, feeds: Mapping[str, np.ndarray]
    ) -> list[np.ndarray]:
        outputs = self._metadata()[1]
        names = list(output_names) if output_names else outputs
        inputs = []
        for key, value in feeds.items():
            arr = np.ascontiguousarray(value)
            tensor = InferInput(key, list(arr.shape), np_to_triton_dtype(arr.dtype))
            tensor.set_data_from_numpy(arr)
            inputs.append(tensor)
        result = self._call(
            lambda c: c.infer(
                self.name,
                inputs,
                outputs=[InferRequestedOutput(n) for n in names],
                client_timeout=TIMEOUT_S,
            )
        )
        return [result.as_numpy(n) for n in names]

    def _metadata(self) -> tuple[list[TensorArg], list[str]]:
        if self._meta is not None:  # every call after the first: no lock
            return self._meta
        with self._lock:  # two cold requests ask once
            if self._meta is None:
                meta = self._call(
                    lambda c: c.get_model_metadata(
                        self.name, as_json=True, client_timeout=TIMEOUT_S
                    )
                )
                self._meta = (
                    [TensorArg(i["name"]) for i in meta["inputs"]],
                    [o["name"] for o in meta["outputs"]],
                )
            return self._meta

    def _call[T](self, fn: Callable[[Any], T]) -> T:
        try:
            return fn(self._client)
        except InferenceServerException as e:
            raise CheckFailure(failure_code(e)) from None


def failure_code(e: InferenceServerException) -> str:
    """Triton answers an unknown model with NOT_FOUND on metadata and UNAVAILABLE ("unknown
    model") on infer; anything else is the server."""
    status = e.status() or ""
    message = (e.message() or "").lower()
    if "NOT_FOUND" in status or "unknown model" in message:
        return "TRITON_MODEL_MISSING"
    return "TRITON_UNAVAILABLE"
