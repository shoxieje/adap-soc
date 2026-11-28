"""Build the Triton model repository from the pinned ONNX models (D-038).

Every active `.onnx` file in `backend/ekyc/models.yaml` is hash-checked in `weights_dir()` and
written to `data/generated/triton/<triton_name>/1/model.onnx`, named after that hash
(`ekyc.checks.triton.triton_name`), with a `config.pbtxt` listing its inputs and outputs in the
graph's order. The folder is rebuilt from scratch, so a run that is no longer pinned is gone.

The copy differs from the pinned file in one way: its declared output shapes are cleared, and
the config takes the shapes onnxruntime infers from the graph (what Triton checks it against).
SCRFD declares the anchor counts of a 640 x 640 input, and #6 and #9 run it at 320; onnxruntime
ignores the declaration, Triton enforces it. The weights and the graph are unchanged.

    cd backend && uv run --with onnx python ../scripts/prepare_triton_models.py
"""

import shutil
import sys
from pathlib import Path
from typing import Any

import onnx
import onnxruntime as ort

from ekyc.checks.triton import triton_name
from ekyc.io import file_sha256
from ekyc.registry import MODELS_REGISTRY, load_registry
from ekyc.weights import weights_dir

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "generated" / "triton"

TRITON_TYPES = {
    "tensor(float)": "TYPE_FP32",
    "tensor(float16)": "TYPE_FP16",
    "tensor(double)": "TYPE_FP64",
    "tensor(int64)": "TYPE_INT64",
    "tensor(int32)": "TYPE_INT32",
    "tensor(uint8)": "TYPE_UINT8",
    "tensor(bool)": "TYPE_BOOL",
}


def tensors(values: list[Any]) -> str:
    """onnxruntime's view of the tensors, the one Triton checks the config against."""
    rows = []
    for v in values:
        dims = [d if isinstance(d, int) and d > 0 else -1 for d in v.shape]
        rows.append(
            f'  {{ name: "{v.name}" data_type: {TRITON_TYPES[v.type]} '
            f"dims: [ {', '.join(map(str, dims))} ] }}"
        )
    return ",\n".join(rows)


def config(name: str, path: Path) -> str:
    session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    # D-038: CPU, 4 intra-op threads, 1 inter-op, as `onnx_session` runs it in the worker
    return f"""name: "{name}"
backend: "onnxruntime"
max_batch_size: 0
input [
{tensors(session.get_inputs())}
]
output [
{tensors(session.get_outputs())}
]
instance_group [ {{ kind: KIND_CPU count: 1 }} ]
parameters {{ key: "intra_op_thread_count" value: {{ string_value: "4" }} }}
parameters {{ key: "inter_op_thread_count" value: {{ string_value: "1" }} }}
"""


def dynamic_outputs(model: onnx.ModelProto) -> onnx.ModelProto:
    for out in model.graph.output:
        for i, d in enumerate(out.type.tensor_type.shape.dim):
            d.ClearField("dim_value")
            d.dim_param = f"{out.name}_d{i}"
    onnx.checker.check_model(model)
    return model


def main() -> int:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)
    for entry in load_registry(MODELS_REGISTRY).values():
        if entry.stage != "active":
            continue
        for filename, sha256 in entry.files.items():
            if not filename.endswith(".onnx"):
                continue
            src = weights_dir() / entry.model_id / entry.run / filename
            if file_sha256(src) != sha256:
                print(f"{src}: SHA-256 is not the pinned one", file=sys.stderr)
                return 1
            name = triton_name(entry.model_id, filename, sha256)
            model = dynamic_outputs(onnx.load(str(src)))
            (OUT / name / "1").mkdir(parents=True)
            onnx.save(model, str(OUT / name / "1" / "model.onnx"))
            (OUT / name / "config.pbtxt").write_text(
                config(name, OUT / name / "1" / "model.onnx")
            )
            print(f"{name}  <- {entry.model_id}/{entry.run}/{filename}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
