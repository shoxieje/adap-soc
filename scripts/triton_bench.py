"""Latency and throughput of every pinned ONNX model, in-process vs on Triton.

Each model gets the input its check sends (the shapes below), `--requests` times from
`--concurrency` threads, through `onnx_session` on the backend `EKYC_INFERENCE_BACKEND` names,
so the numbers are the checks' own path. The first call (load, warm-up) is left out.

    cd backend
    uv run python ../scripts/triton_bench.py --concurrency 1 4
    EKYC_INFERENCE_BACKEND=triton uv run python ../scripts/triton_bench.py --concurrency 1 4
"""

import argparse
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from ekyc.checks.document.forgery import FRG_MODEL
from ekyc.checks.document.ocr import OCR_DET_MODEL, OCR_REC_MODEL
from ekyc.checks.person.deepfake import COMMUNITY_FORENSICS
from ekyc.checks.person.faces import DETECTOR, EMBEDDER
from ekyc.checks.person.spoof import LIVE1, MINIFASNET
from ekyc.checks.triton import inference_backend
from ekyc.timing import Timer

# (name, pinned model, input shape as the check sends it)
CASES = [
    ("SCRFD det 640 (#5)", DETECTOR, (1, 3, 640, 640)),
    ("SCRFD det 320 (#6, #9)", DETECTOR, (1, 3, 320, 320)),
    ("ArcFace embed (#5, #9)", EMBEDDER, (1, 3, 112, 112)),
    ("FRG-1 forgery (#4)", FRG_MODEL, (1, 3, 480, 768)),
    ("LIVE-1 spoof (#6)", LIVE1, (1, 3, 224, 224)),
    ("MiniFASNet (L1 only)", MINIFASNET, (1, 3, 80, 80)),
    ("CommFor deepfake (#7)", COMMUNITY_FORENSICS, (1, 3, 384, 384)),
    ("OCR det 960 (#2)", OCR_DET_MODEL, (1, 3, 608, 960)),
    ("OCR rec line (#2)", OCR_REC_MODEL, (1, 3, 64, 512)),
]


def bench(model, shape, requests: int, concurrency: int) -> tuple[float, float, float]:
    session = model.get(Timer())
    name = session.get_inputs()[0].name
    blob = np.random.default_rng(0).standard_normal(shape).astype(np.float32)
    session.run(None, {name: blob})  # warm-up

    def one(_: int) -> float:
        start = time.perf_counter()
        session.run(None, {name: blob})
        return (time.perf_counter() - start) * 1000

    start = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        ms = sorted(pool.map(one, range(requests)))
    wall = time.perf_counter() - start
    return statistics.median(ms), ms[int(0.95 * (len(ms) - 1))], requests / wall


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--requests", type=int, default=40)
    p.add_argument("--concurrency", type=int, nargs="+", default=[1, 4])
    args = p.parse_args()
    print(f"backend {inference_backend()}, {args.requests} requests per row")
    print(f"{'model':26} {'conc':>4} {'p50 ms':>8} {'p95 ms':>8} {'req/s':>7}")
    for label, model, shape in CASES:
        for c in args.concurrency:
            p50, p95, rps = bench(model, shape, args.requests, c)
            print(f"{label:26} {c:4} {p50:8.1f} {p95:8.1f} {rps:7.1f}", flush=True)


if __name__ == "__main__":
    main()
