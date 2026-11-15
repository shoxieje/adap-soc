# eval: the final checkpoint (L1 + L2 + L3)

**Owners:** M2 (L2 batch runner, L3 safety suite, report generator); M3 (shared L1 metrics
harness `backend/ekyc/eval/metrics.py`: false-alarm rate at fixed recall, bootstrap 95% CIs;
**built**); each component owner (their L1 benchmark). Plan: `docs/tech/eval-plan.md`.

| Command | What | Status |
|---|---|---|
| `make eval-l3` | Safety suite: import boundary (S-13), policy properties (S-14), planner schema (S-2) | **Built** (fast subset; red-team cases come in W5) |
| `make eval-l1 CHECK=<name>` | One L1 benchmark on its public test split | Not built |
| `make eval-l1-all` | All L1 benchmarks | Not built |
| `make eval-l2 SET=applicants-v1.0` | End-to-end batch through `ekyc.service`, writes `eval/reports/<run_id>/` | Not built (W1: `run_batch.py` v0) |
| `make final-checkpoint` | L1 + L2 + L3 + audit replay, one report | Not built |

Planned layout: `run_batch.py` (L2, calls `ekyc.service` like the API does, cached LLM
responses, fixed seeds), `l1/<check>.py` (each imports `ekyc.eval.metrics`), `redteam/` (versioned cases, at
least 150, VI + EN), `reports/` (generated, git-ignored).

Rules (eval-plan §1.1): thresholds chosen on validation, reported on test; identity-disjoint
face data; every headline metric with a 95% CI; every run writes a manifest (dataset versions,
model versions, thresholds fingerprint, prompt versions, git SHA). Record each run in
`docs/logs/experiment-log.md`.
