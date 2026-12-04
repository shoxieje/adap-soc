# r6g.large deployment preparation — 2026-12-03

Branch `lead/ec2-r6g-deploy`, base `3d65722` plus uncommitted deployment changes. D-059 is the
host choice; `deploy/README.md` is the runbook. Preparation made no AWS, DNS or public-tunnel
changes. Ubuntu installation, SSH, public TLS/cutover and load testing on EC2 remain pending.

## Local environment

Apple M3 Pro; native Linux/ARM64 Docker VM, 11 guest CPUs, about 8.8 GiB RAM. Deployment
containers shared guest CPUs 0–1. One API process/checks worker/AML worker, Triton 26.10,
eight pinned CPU ONNX models (1 instance x 1 intra-op thread), PostgreSQL 18 + pgvector 0.8.7.
LLM disabled; no host ports. The ARM64 backend image built successfully. This is deployment
verification, not an accuracy benchmark or a prediction of Graviton2 throughput.

Fresh project `agentic-ekyc-ec2-smoke`, private ignored env, new named volumes. Existing
development/deployment volumes were not used. Model generation preserved the benchmark
repository and rejected `--threads 0` and output outside `data/generated` with exit code 2.

## Raw excerpts

`DEPLOY_ENV=data/generated/ec2-smoke.env make deploy-check`:

```text
PASS built frontend and API health
PASS PostgreSQL, pgvector 0.8.7, application and job tables
PASS all pinned weights, 8 CPU Triton models, one instance/thread per model
{"status": "pass", "triton_models": 8, "llm_provider": "disabled"}
```

`DEPLOY_ENV=data/generated/ec2-smoke.env make deploy-rehearse` (second batch):

```json
{"cases":24,"checks":240,"statuses":{"approved":4,"in_review":20},"input_errors":{"MULTIPLE_FACES_ON_CARD":9,"IDENTITY_FIELDS_UNREADABLE":1},"unexpected_check_errors":0,"idempotent_retry":"pass","wall_seconds":122.7}
```

The first batch also completed 24 cases/240 checks. Its initial assertion rejected all error
statuses, including documented bad-input results. The corrected rehearsal accepts only the two
named input-error categories; all other errors fail it. Both batches were retained (48 cases,
480 check rows). No product policy/check code was changed.

Authenticated private API reset/advance/poll exercised the real AML worker and mounted IBM file:

```json
{"status":"pass","transactions":482751,"alerts":662,"check_error_alerts":0,"wall_seconds":75.3}
```

One `docker stats` sample during AML processing, not a peak measurement: API 265.4 MiB,
checks worker 299 MiB, AML worker 2.49 GiB, Triton 1.073 GiB, PostgreSQL 88.56 MiB — about
4.2 GiB combined.

## Backup and restore

`DEPLOY_ENV=data/generated/ec2-smoke.env bash deploy/backup.sh data/generated/ec2-backup-test`
completed, with app/worker stop and restart in its output. The original project was then stopped
with `down` (volumes retained). A new project `agentic-ekyc-ec2-restore-smoke` restored the dump
using `pg_restore --exit-on-error` and restored the encrypted archive with the original secrets.

Before starting restored workers, all image-store blobs were authenticated/decrypted through
`ImageStore.get`; their aggregate plaintext checksum and the database counts matched:

```text
PASS backup/restore: matching database counts and 864 authenticated decrypted blobs
{"alert":662,"audit_event":49,"checkrun":480,"onboarding_session":48,"review_case":702}
plaintext_sha256: 1758c509bd56f46c02bb12a20a94d0b950016ce063d9a2022ac63ef704a1aa7d
```

The restored full stack passed `make deploy-check`. Both local projects were stopped after
verification, retaining volumes and backup. Off-host backup storage is not configured.

## Source verification and limits

- `make check`: backend Ruff, formatting, mypy, ty and **2,610 tests passed**. Frontend Biome
  failed on two pre-existing generated artifacts: `frontend/demo-recording/timeline.json` and
  `frontend/test-results/demo-flow-staff-live-view-cohort-queue-and-case-review-chromium/error-context.md`.
  Those artifacts were left alone; the original full gate is still locally blocked by them.
- A fresh `mypy --no-incremental app ekyc tests` in the actual checkout passed (356 source files).
- `make check-frontend` in a source copy excluding ignored artifacts: Biome checked 168 files,
  TypeScript passed, **102 tests passed**.
- Credential-creation tests: **2 passed** (distinct secrets, mode 0600, no secret output, no overwrite).
- `make compose-config`, deployment assertions (ARM64, shared two-CPU set, no published ports,
  production settings, one API/checks worker, required Triton), shell syntax and targeted Python
  lint/format checks passed. `git diff --check` passed.

Raw logs and fingerprints are in ignored `data/generated/ec2-*`. No PR gate, AWS deployment,
public cutover or live LLM integration is represented as complete by this preparation.
