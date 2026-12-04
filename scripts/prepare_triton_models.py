"""Build the Triton model repository from the pinned ONNX models (D-038).

Every active `.onnx` file in `backend/ekyc/models.yaml` is hash-checked in `weights_dir()` and
written to `data/generated/triton/<triton_name>/1/model.onnx`, named after that hash
(`ekyc.checks.triton.triton_name`), with a `config.pbtxt` listing its inputs and outputs in the
graph's order. Every file is checked before anything is written; the folder then holds
exactly the pinned set, so a run that is no longer pinned is gone.

The copy differs from the pinned file in one way: its declared output shapes are cleared, and
the config takes the shapes onnxruntime infers from the graph (what Triton checks it against).
SCRFD declares the anchor counts of a 640 x 640 input, and #6 and #9 run it at 320; onnxruntime
ignores the declaration, Triton enforces it. The weights and the graph are unchanged.

    cd backend && uv run --with onnx python ../scripts/prepare_triton_models.py
"""

import argparse
import shutil
import sys
import tempfile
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


def config(name: str, path: Path, instances: int, threads: int) -> str:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    session = ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])
    # Local default: 2 instances x 2 threads (TRITON-1/bench-r02). The r6g.large deployment
    # explicitly uses 1 x 1, keeping room for pre/post-processing, PostgreSQL and AML.
    return f"""name: "{name}"
backend: "onnxruntime"
max_batch_size: 0
input [
{tensors(session.get_inputs())}
]
output [
{tensors(session.get_outputs())}
]
instance_group [ {{ kind: KIND_CPU count: {instances} }} ]
parameters {{ key: "intra_op_thread_count" value: {{ string_value: "{threads}" }} }}
parameters {{ key: "inter_op_thread_count" value: {{ string_value: "1" }} }}
"""


def dynamic_outputs(model: onnx.ModelProto) -> onnx.ModelProto:
    for out in model.graph.output:
        for i, d in enumerate(out.type.tensor_type.shape.dim):
            d.ClearField("dim_value")
            d.dim_param = f"{out.name}_d{i}"
    onnx.checker.check_model(model)
    return model


def pinned_onnx() -> list[tuple[str, Path]]:
    """(Triton name, pinned file) for every active `.onnx` file; exits if one is missing or
    is not the pinned file, before anything is written."""
    files = []
    for entry in load_registry(MODELS_REGISTRY).values():
        if entry.stage != "active":
            continue
        for filename, sha256 in entry.files.items():
            if not filename.endswith(".onnx"):
                continue
            src = weights_dir() / entry.model_id / entry.run / filename
            if not src.is_file() or file_sha256(src) != sha256:
                sys.exit(f"{src}: missing, or not the pinned file (models.yaml)")
            files.append((triton_name(entry.model_id, filename, sha256), src))
    return files


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--output", type=Path, default=OUT)
    parser.add_argument("--instances", type=int, default=2)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if args.instances < 1 or args.threads < 1:
        parser.error("--instances and --threads must be positive")
    out = args.output.resolve()
    generated = (ROOT / "data/generated").resolve()
    if out == generated or not out.is_relative_to(generated):
        parser.error("--output must be a subdirectory of data/generated")
    files = pinned_onnx()
    out.mkdir(parents=True, exist_ok=True)
    # Build beside OUT, then swap the entries inside it: a running Triton's bind mount keeps
    # pointing at OUT itself, so `docker compose restart triton` loads the new set.
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)
        for name, src in files:
            (stage / name / "1").mkdir(parents=True)
            onnx.save(
                dynamic_outputs(onnx.load(str(src))),
                str(stage / name / "1" / "model.onnx"),
            )
            (stage / name / "config.pbtxt").write_text(
                config(
                    name,
                    stage / name / "1" / "model.onnx",
                    args.instances,
                    args.threads,
                )
            )
            print(f"{name}  <- {src.relative_to(weights_dir())}")
        for old in out.iterdir():
            shutil.rmtree(old)
        for new in stage.iterdir():
            new.rename(out / new.name)


if __name__ == "__main__":
    main()
