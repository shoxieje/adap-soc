"""The Triton backend: the checks' session calls reach the hash-named model, and a server
that is missing the model, down or slow is a CheckFailure (the check's `error`)."""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from tritonclient.utils import InferenceServerException

from ekyc.checks.base import CheckFailure
from ekyc.checks.person.faces import onnx_session
from ekyc.checks.triton import (
    TIMEOUT_S,
    TritonSession,
    inference_backend,
    shared_client,
    triton_name,
)
from ekyc.io import file_sha256

META = {
    "inputs": [{"name": "input.1"}],
    "outputs": [{"name": "451"}, {"name": "448"}],  # the model's order, not sorted
}


class FakeResult:
    def __init__(self, arrays: dict[str, np.ndarray]) -> None:
        self.arrays = arrays

    def as_numpy(self, name: str) -> np.ndarray:
        return self.arrays[name]


class FakeClient:
    """`error` is raised by the call named in `on` (metadata, infer)."""

    def __init__(
        self, error: InferenceServerException | None = None, on: str = "metadata"
    ) -> None:
        self.error, self.on = error, on
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get_model_metadata(self, name: str, **kw: Any) -> dict[str, Any]:
        self.calls.append(("metadata", {"name": name, **kw}))
        if self.error is not None and self.on == "metadata":
            raise self.error
        return META

    def infer(self, name: str, inputs: list[Any], **kw: Any) -> FakeResult:
        self.calls.append(("infer", {"name": name, "inputs": inputs, **kw}))
        if self.error is not None and self.on == "infer":
            raise self.error
        return FakeResult({"448": np.zeros((3, 1)), "451": np.ones((3, 4))})


def test_the_model_name_carries_the_pinned_hash() -> None:
    sha = "081894764f08" + "0" * 52
    assert triton_name("FRG-1", "model.onnx", sha) == "FRG-1-model-081894764f08"
    assert (
        triton_name("ocr-1", "viesvtr_v7.onnx", sha) == "ocr-1-viesvtr_v7-081894764f08"
    )


def test_run_sends_the_feeds_and_returns_outputs_in_the_models_order() -> None:
    client = FakeClient()
    session = TritonSession("m", client)
    assert session.get_inputs()[0].name == "input.1"
    blob = np.zeros((1, 3, 320, 320), dtype=np.float32)

    out = session.run(None, {"input.1": blob})

    assert [o.shape for o in out] == [
        (3, 4),
        (3, 1),
    ]  # 451 then 448, as the model lists
    kind, call = client.calls[-1]
    assert kind == "infer" and call["name"] == "m"
    (sent,) = call["inputs"]
    assert (sent.name(), sent.shape(), sent.datatype()) == (
        "input.1",
        [1, 3, 320, 320],
        "FP32",
    )
    assert [o.name() for o in call["outputs"]] == ["451", "448"]


def test_every_call_has_the_timeout() -> None:
    client = FakeClient()
    TritonSession("m", client).run(None, {"x": np.zeros(1, dtype=np.float32)})
    assert [c["client_timeout"] for _, c in client.calls] == [TIMEOUT_S, TIMEOUT_S]


def test_run_without_get_inputs_first_still_reads_the_outputs() -> None:
    """#7 names its input itself and calls run() alone."""
    out = TritonSession("m", FakeClient()).run(None, {"pixel_values": np.zeros(1)})
    assert len(out) == 2


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (
            InferenceServerException("not found", "StatusCode.NOT_FOUND"),
            "TRITON_MODEL_MISSING",
        ),
        (
            InferenceServerException(
                "Request for unknown model: 'm' is not found", "StatusCode.UNAVAILABLE"
            ),
            "TRITON_MODEL_MISSING",
        ),
        (
            InferenceServerException("failed to connect", "StatusCode.UNAVAILABLE"),
            "TRITON_UNAVAILABLE",
        ),
        (
            InferenceServerException(
                "Deadline Exceeded", "StatusCode.DEADLINE_EXCEEDED"
            ),
            "TRITON_UNAVAILABLE",
        ),
    ],
)
@pytest.mark.parametrize("on", ["metadata", "infer"])
def test_a_server_failure_is_a_check_failure(
    error: InferenceServerException, code: str, on: str
) -> None:
    client = FakeClient(error, on=on)
    with pytest.raises(CheckFailure) as e:
        TritonSession("m", client).run(None, {"x": np.zeros(1)})
    assert e.value.code == code
    assert client.calls[-1][0] == on  # the failure came from that call


def test_metadata_is_asked_again_after_a_failure() -> None:
    """A server that was down on the first call is used once it is up."""
    client = FakeClient(InferenceServerException("down", "StatusCode.UNAVAILABLE"))
    session = TritonSession("m", client)
    with pytest.raises(CheckFailure):
        session.get_inputs()
    client.error = None
    assert session.get_inputs()[0].name == "input.1"


def test_the_backend_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "FRG-1" / "r03" / "model.onnx"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not a real graph")

    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "triton")
    session = onnx_session(path)
    assert isinstance(session, TritonSession)
    assert session.name == triton_name("FRG-1", "model.onnx", file_sha256(path))

    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "local")
    assert inference_backend() == "local"
    monkeypatch.setenv("EKYC_INFERENCE_BACKEND", "gpu")
    with pytest.raises(ValueError):
        inference_backend()


def test_every_model_shares_one_channel_per_server() -> None:
    assert shared_client("localhost:18001") is shared_client("localhost:18001")
    assert shared_client("localhost:18001") is not shared_client("localhost:18002")
