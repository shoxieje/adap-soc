# checks: deterministic onboarding checks #1-#10

**Owners:** M1 (document group A, person group B), M2 (blacklist #8, attempt pattern #10).

Every check implements `Check` in `base.py`: `run(CheckInput, CheckThreshold) -> CheckResult`.
Same input, same result. Each starts as a `StubCheck` that returns `error`, so a case on stubs goes to review, never GREEN.
A real check never reports `pass` for input it did not score: missing or unreadable input is `error`.

**To replace a stub:** bind the real object to the same name in the subpackage's
`__init__.py` (e.g. `FACE_MATCH = ArcFaceMatch(...)`). Keep `name` and `number`. Add the
threshold to `ekyc/policy/thresholds.yaml`, chosen on a validation split (`ekyc/eval/metrics.py`
maps APCER, BPCER and FAR targets onto its operating-point functions); the check reads it from
the `cfg` it is given, never from a hard-coded number.

**Building blocks** (use them; they keep every check's result, timing and failures alike):

| Piece | Where | What it does |
|---|---|---|
| `ScoredCheck` + `Score` | `base.py` | Implement `_score(inp, t) -> Score(value, reasons, evidence)`. The value is in [0, 1] for every check (a model with another range is mapped by the check: ArcFace cosine is clamped at 0); `run()` maps it to a status with `status_from_score()` and builds the result. A value outside [0, 1] is `error` with `SCORE_OUT_OF_RANGE` |
| `CheckFailure(code)` | `base.py` | Raise it when the input cannot be scored (`IMAGE_UNREADABLE`, `CARD_NOT_FOUND`, `NO_FACE`, `MODEL_MISSING`): the result is `error` with that reason |
| `check_result()` | `base.py` | Builds the `CheckResult` for a check whose rules set the status directly (#3) |
| `Timer` | `ekyc/timing.py` | `with t.stage("infer"):` gives `latency_ms` and `timings_ms` per stage |
| `PinnedModel` | `pinned.py` | Weights pinned by run and SHA-256 (D-038), loaded lazily; `version` is the `model_version`; a missing file is `MODEL_MISSING`, another file `MODEL_HASH_MISMATCH` (never loaded), an unreadable one or a loader that raises `MODEL_UNREADABLE`; every pinned model loads through it, #12 included (`risk/aml/model.pinned`); the hash and load are timed as the `model_load` stage; a lock makes concurrent cold calls load once |
| `load_image()` | `images.py` | An image from the store, upright and RGB, or `IMAGE_UNREADABLE` |

**Contract:** returns a valid `CheckResult` (`ekyc/contracts/check.py`) even on failure (status
`error`). `evidence` holds references, never raw images. Checks never import `ekyc.agent`,
`ekyc.policy`, `ekyc.hitl` or `contracts.decision`.

| Subpackage | Checks | Owner |
|---|---|---|
| `document/` | #1 quality gate, #2 OCR, #3 CCCD rules, #4 forgery / recapture | M1 |
| `person/` | #5 face match, #6 liveness, #7 deepfake (report-only), #9 duplicate face | M1 |
| `blacklist/` | #8 blacklist (simulated list) | M2 |
| `attempts/` | #10 attempt pattern | M2 |

`registry.py` holds the default order (the fallback order, baseline B3).

**Where the models run.** `onnx_session` (`person/faces.py`) loads every pinned ONNX model of
#2, #4, #5, #6, #7 and #9. `EKYC_INFERENCE_BACKEND=local` (the default) runs it with onnxruntime
in the worker; `triton` sends the same tensors to NVIDIA Triton (`triton.py`, D-053), and the
check's own code does everything else, so both give the same results (`scripts/triton_parity.py`).
The Triton model is named after the pinned file's SHA-256: a worker pinned to another run gets
`TRITON_MODEL_MISSING`, a server that is down or past the 10 s call timeout
`TRITON_UNAVAILABLE`; both are `error`, never a pass. To run it:

```bash
make triton   # builds data/generated/triton/ from models.yaml, (re)starts Triton, runs four worker-checks on it
```

`make triton` sets the backend and four workers for that one start; to keep them across
`docker compose up`, put `EKYC_INFERENCE_BACKEND=triton`, `COMPOSE_PROFILES=triton` and
`CHECKS_WORKERS=4` in `.env`. Triton's models run as two instances of two threads each, the
fastest setting with four workers and slower than local with one (TRITON-1/bench-r02): keep
the three together. Several workers are safe because #9 searches and enrols under one lock
and #10 counts under a lock per ID number. After a re-pin, rebuild
the backend image (it carries `models.yaml`), then run `make triton` again. With the profile on,
the worker starts once Triton is healthy; if Triton never gets there, the worker starts anyway
and its model checks return `TRITON_UNAVAILABLE`: `error`, so the case goes to review.
