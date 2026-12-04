# Combined KYC and ARM64 release preparation — 2026-12-04

Base: current main `bc2e233`, preserving PR #129's UI/MLOps and single-staff-role changes.
The earlier deployment and document-admission worktrees were combined on
`codex/kyc-deploy-integration`. No EC2 installation, production restart, tunnel cutover or
GitHub deployment workflow was performed. The user deleted the incorrect EC2 instance;
the obsolete local `ekyc_k.pem` was removed at their request.

## Release assembly

- DOC-1/r03 remains frozen at confidence 0.902, ONNX SHA-256
  `72235e27f6361d8ab506d9be47a35610defb1db0f461603bdfe1b5ed23c979f2`.
- All 17 protected classifier artifacts/sources and 12 quality/routing sources match the
  recorded quality-v5 freeze. The installed release passes the externally pinned verifier.
- Generic capture validity (#14), document type/side (#13), and supported-card quality (#1)
  gate identity checks on both upload and onboarding. All frozen thresholds are unchanged.
- The admission migration follows main's staff-role migration; `alembic heads` has one head.
- API and check worker both use the same nine pinned CPU Triton models, one instance/thread
  each. Private checks compare API/worker pins, policy fingerprint, schema and model hashes.
- Rehearsal includes six actual multipart upload canaries, persistence/idempotency, and a
  24-case cohort with safe gate stopping and complete downstream coverage when admitted.
- The deployment decision is D-059: main already used D-058 for the staff-role change.
- Image builds use the frozen Bun lock with all workspace manifests present and exclude
  Python development/training dependencies. The UI scorecard identifies the opened DOC-1
  and quality holdouts and does not present them as production/device accuracy.

## Local checks

Raw logs remain in ignored `data/generated/integration-*` in the integration checkout.

- `make check`: 2,694 backend tests, 104 frontend tests; Ruff, mypy, ty, Biome and tsc pass.
- Optimized `make test-integration`: 199 passed in 28.44 seconds on a fresh PostgreSQL 18
  database; all migrations succeeded and its unique project/volume were removed afterwards.
- Training implementation gate: mypy and 4 tests pass, in a separate Torch process.
- Browser admission recovery: 4 passed.
- Six configured real-model development probes pass locally: front/back ready, wrong side,
  unsupported replacement, blur and blank-frame retakes. No classifier injection or tuning.
- `make compose-config`, `actionlint`, shell checks, attribution/secret/large-file hooks and
  the import boundary pass. Frozen CSV bytes/CRLF are preserved for their recorded hashes.
- The combined ARM64 image built: `sha256:1f69771256011f51ff72c08e230941ca4e8e57148a3692973cb8379f5bd29081`.
  The local network preferred a slow IPv6 route; an ignored build-only IPv4 override for the
  public Python wheel CDN completed the build. Production configuration retains ordinary DNS.
- Private `deploy-up` passed health checks. `deploy-check` passed the frontend/API, pgvector
  0.8.7, admission schema, identical API/worker model pins/policy, and all nine 1x1 CPU models.
- `deploy-rehearse` passed all six multipart upload probes and idempotent retries. The fresh
  24-case cohort completed 288 checks: 4 approved, 20 in review, 0 unexpected check errors.
  Ten documented input errors remained (9 ambiguous card portraits, 1 unreadable identity).
  All 24 cases exercised the complete 12-check flow. Total local rehearsal time: 140.3 seconds,
  with the laptop CI running concurrently; this is not a Graviton or accuracy benchmark.

## On-demand runner

The user selected native macOS ARM64, installer 2.336.0, `team-163-shoxieje`, `team-163`.
The official archive SHA-256 was verified. Registration succeeded with the user-supplied
token; no alternative token was generated. Phoenix shows it online with
`self-hosted, macOS, ARM64, team-163`, and the initial `run.sh` connection reported version 2.336.0. GitHub then automatically updated
the listener to 2.338.2; no alternative installer was substituted.
No service/startup item is installed. GitHub dispatched PR #130's `check` job to
`team-163-shoxieje` in run `47368957433`. Final CI conclusions are tracked in
[PR #130 checks](https://github.com/AI20K-Build-Phase-Cohort-5/P-163/pull/130/checks).
A regression check enforces separate CI/deployment labels: the future deployment runner
must register without the generic `self-hosted` label, so PR jobs cannot reach it.
The first run exposed unnecessary remote cache upload overhead. Self-hosted jobs now retain
local uv/Bun caches without remote cache upload or global cache pruning.

A controlled benchmark on the new EC2 host remains future work. It must record the actual
image/model/configuration hashes and measure uploads, queue wait, worker latency, throughput,
peak resources and failures under concurrent AML/onboarding. These local checks establish
release wiring, not Graviton performance or real-citizen accuracy.
