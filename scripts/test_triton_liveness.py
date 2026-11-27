"""Phase 3.5 gRPC parity test for `liveness_spoof` (LIVE-1/r02) and `rules` (CCCDRules).

Usage:
  uv run --no-sync --directory backend python ../scripts/test_triton_liveness.py
  uv run --no-sync --directory backend python ../scripts/test_triton_liveness.py --image path/to/face.jpg
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import onnxruntime as ort
from PIL import Image, ImageOps
import tritonclient.grpc as grpcclient

_REPO_ROOT = Path(__file__).resolve().parents[1]
_BACKEND_DIR = _REPO_ROOT / "backend"
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from ekyc.checks.document.rules import CCCDRules  # noqa: E402
from ekyc.checks.person.faces import InsightFace  # noqa: E402
from ekyc.checks.person.spoof import LIVE1_SIZE, MEAN, REAL, STD, Live1, spoof_crop  # noqa: E402
from ekyc.contracts.check import CheckInput  # noqa: E402
from ekyc.contracts.thresholds import CheckThreshold  # noqa: E402
from ekyc.timing import Timer  # noqa: E402
from ekyc.weights import weights_dir  # noqa: E402


def _decode_bytes_scalar(arr: np.ndarray) -> str:
    val = arr.reshape(-1)[0]
    if isinstance(val, (bytes, bytearray, np.bytes_)):
        return bytes(val).decode("utf-8")
    return str(val)


def _find_sample_face() -> Path | None:
    raw_root = _REPO_ROOT / "data" / "raw"
    for candidate_dir in (
        raw_root / "golden" / "sd-faces",
        raw_root / "face-celeb-vi",
        raw_root / "lfw",
    ):
        if candidate_dir.exists():
            for ext in ("*.jpg", "*.png", "*.jpeg"):
                found = next(candidate_dir.rglob(ext), None)
                if found is not None:
                    return found
    return None


def _test_liveness_spoof_raw(client: grpcclient.InferenceServerClient) -> bool:
    onnx_path = weights_dir() / "LIVE-1" / "r02" / "model.onnx"
    sess = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    rng = np.random.default_rng(505)
    ok = True

    for batch in (1, 4):
        blob = rng.uniform(-1.5, 1.5, size=(batch, 3, LIVE1_SIZE, LIVE1_SIZE)).astype(np.float32)
        local_probs = np.asarray(sess.run(None, {"input": blob})[0], dtype=np.float32)

        inp = grpcclient.InferInput("input", list(blob.shape), "FP32")
        inp.set_data_from_numpy(blob)
        out_req = grpcclient.InferRequestedOutput("probs")

        t0 = time.perf_counter()
        res = client.infer(model_name="liveness_spoof", inputs=[inp], outputs=[out_req])
        dt_ms = (time.perf_counter() - t0) * 1000.0
        triton_probs = np.asarray(res.as_numpy("probs"), dtype=np.float32)

        max_diff = float(np.max(np.abs(local_probs - triton_probs)))
        matched = (
            local_probs.shape == triton_probs.shape
            and np.allclose(local_probs, triton_probs, atol=1e-4)
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] liveness_spoof raw (batch={batch}): max_abs_diff={max_diff:.2e} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def _test_e2e_liveness_spoof(
    client: grpcclient.InferenceServerClient, image_path: Path
) -> bool:
    img = ImageOps.exif_transpose(Image.open(image_path)).convert("RGB")
    detector = InsightFace(input_size=320)
    t = Timer()
    faces = detector.detect(img, t)
    if not faces:
        print(f"[SKIP] e2e liveness_spoof ({image_path.name}): no face detected")
        return True
    face = faces[0]

    local_p = Live1().p_real(img, face, t)

    rgb = np.asarray(spoof_crop(img, face, size=LIVE1_SIZE), dtype=np.float32)
    x = (rgb / 255.0 - MEAN) / STD
    blob = np.ascontiguousarray(x.transpose(2, 0, 1)[None]).astype(np.float32)

    inp = grpcclient.InferInput("input", list(blob.shape), "FP32")
    inp.set_data_from_numpy(blob)
    out_req = grpcclient.InferRequestedOutput("probs")

    t0 = time.perf_counter()
    res = client.infer(model_name="liveness_spoof", inputs=[inp], outputs=[out_req])
    dt_ms = (time.perf_counter() - t0) * 1000.0
    triton_p = float(np.asarray(res.as_numpy("probs"), dtype=np.float64).reshape(-1)[REAL])

    diff = abs(local_p - triton_p)
    matched = diff <= 1e-4
    tag = "PASS" if matched else "FAIL"
    print(
        f"[{tag}] e2e liveness_spoof ({image_path.name}): local_p={local_p:.6f} "
        f"triton_p={triton_p:.6f} (diff={diff:.2e}) | gRPC={dt_ms:.1f} ms"
    )
    return matched


def _test_rules_parity(client: grpcclient.InferenceServerClient) -> bool:
    checker = CCCDRules()
    cfg = CheckThreshold(direction="higher_is_safer", threshold=None)
    as_of = date(2026, 11, 26)

    cases: list[tuple[str, dict[str, str]]] = [
        (
            "valid_cccd",
            {"id_number": "001099012345", "dob": "01/01/1999", "sex": "Nam", "expiry_date": "01/01/2039"},
        ),
        (
            "expired_cccd",
            {"id_number": "001099012345", "dob": "01/01/1999", "sex": "Nam", "expiry_date": "01/01/2020"},
        ),
        (
            "century_sex_mismatch",
            {"id_number": "001299012345", "dob": "01/01/1999", "sex": "Nam", "expiry_date": "01/01/2039"},
        ),
        (
            "missing_dob",
            {"id_number": "001099012345", "dob": "", "sex": "Nam", "expiry_date": "01/01/2039"},
        ),
    ]

    ok = True
    for name, fields in cases:
        local_res = checker.run(
            CheckInput(subject_id="rules-test", as_of=as_of, fields=fields), cfg
        )
        local_score = -1.0 if local_res.score is None else float(local_res.score)

        in_fields = grpcclient.InferInput("fields_json", [1], "BYTES")
        in_fields.set_data_from_numpy(np.array([json.dumps(fields).encode("utf-8")], dtype=np.object_))
        in_asof = grpcclient.InferInput("as_of", [1], "BYTES")
        in_asof.set_data_from_numpy(np.array([as_of.isoformat().encode("utf-8")], dtype=np.object_))

        outs = [
            grpcclient.InferRequestedOutput("status"),
            grpcclient.InferRequestedOutput("score"),
            grpcclient.InferRequestedOutput("reasons_json"),
            grpcclient.InferRequestedOutput("evidence_json"),
        ]
        t0 = time.perf_counter()
        res = client.infer(model_name="rules", inputs=[in_fields, in_asof], outputs=outs)
        dt_ms = (time.perf_counter() - t0) * 1000.0

        t_status = _decode_bytes_scalar(res.as_numpy("status"))
        t_score = float(res.as_numpy("score").reshape(-1)[0])
        t_reasons = json.loads(_decode_bytes_scalar(res.as_numpy("reasons_json")))
        t_evidence = json.loads(_decode_bytes_scalar(res.as_numpy("evidence_json")))

        matched = (
            local_res.status == t_status
            and abs(local_score - t_score) <= 1e-6
            and local_res.reasons == t_reasons
            and local_res.evidence == t_evidence
        )
        tag = "PASS" if matched else "FAIL"
        print(
            f"[{tag}] rules ({name}): status={t_status}, reasons={t_reasons} | gRPC={dt_ms:.1f} ms"
        )
        if not matched:
            ok = False
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Triton liveness_spoof + rules parity.")
    parser.add_argument("--url", default="localhost:8001", help="Triton gRPC endpoint")
    parser.add_argument("--image", type=Path, default=None, help="Optional face image path")
    args = parser.parse_args()

    client = grpcclient.InferenceServerClient(url=args.url)
    if not client.is_server_ready():
        print(f"[FAIL] Triton server at {args.url} is not ready.", file=sys.stderr)
        return 1
    for m in ("liveness_spoof", "rules"):
        if not client.is_model_ready(m):
            print(f"[FAIL] Model {m!r} is not ready on Triton.", file=sys.stderr)
            return 1

    ok = _test_liveness_spoof_raw(client)
    sample = args.image or _find_sample_face()
    if sample is not None:
        ok &= _test_e2e_liveness_spoof(client, sample)
    else:
        print("[INFO] No local sample face found in data/raw; skipped e2e liveness_spoof image check.")
    ok &= _test_rules_parity(client)

    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
