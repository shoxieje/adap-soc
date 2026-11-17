# checks: deterministic onboarding checks #1-#10

**Owners:** M1 (document group A, person group B), M2 (blacklist #8, attempt pattern #10).

Every check implements `Check` in `base.py`: `run(CheckInput, CheckThreshold) -> CheckResult`.
Same input, same result. Each starts as a `StubCheck` that returns `error`, so a case on stubs goes to review, never GREEN.
A real check never reports `pass` for input it did not score: missing or unreadable input is `error`.

**To replace a stub:** bind the real object to the same name in the subpackage's
`__init__.py` (e.g. `FACE_MATCH = ArcFaceMatch(...)`). Keep `name` and `number`. Use
`status_from_score()` for the score -> status rule, and read thresholds from the `cfg` you are
given, never from a hard-coded number. Add the threshold to `ekyc/policy/thresholds.yaml`,
chosen on a validation split.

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
