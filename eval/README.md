# eval: the final checkpoint (L1 + L2 + L3)

**Owners:** M2 (L2 batch runner, L3 safety suite, report generator); M3 (shared L1 metrics
harness `backend/ekyc/eval/metrics.py`: false-alarm rate at fixed recall, bootstrap 95% CIs;
**built**); each component owner (their L1 benchmark). Plan: `docs/tech/eval-plan.md`.

| Command | What | Status |
|---|---|---|
| `make eval-l3` | C2 safety: schema, policy, reviewer and investigator guards, bilingual red team, LLM input firewall, roles, audit chain | Built: 160-case red team (`safety-v1`), 150 firewall cases + 30 reviewer-output cases |
| `make eval-l1 CHECK=<name>` | One L1 benchmark on its public test split | Not built |
| `make eval-l1-all` | All L1 benchmarks | Not built |
| `make eval-l2 SET=applicants-v0.5 RUN=c2-01` | Labelled onboarding through `ekyc.service`, writes `eval/reports/<run_id>/` | Runner and reproducible 500-case wiring input built; strict capture-backed input and transaction leg pending |
| `make final-checkpoint` | L1 + L2 + L3 + audit replay, one report | Not built |

L1 #12 (AML detector vs B1, with 95% CIs): `uv run --directory backend python ../eval/l1/aml.py` (harness `ekyc.risk.aml.l1_run`; the validation part only, `--part test` is refused: the test result opens through `ekyc.registry.read_sealed`). Writes `eval/reports/<run_id>/summary.json` and `report.md` (git-ignored). The test result of row 12 is not built yet: at the final run it is written once as a `*.sealed.json` for the active `aml-1` run and opened only through `read_sealed`, which logs the read (D-038).

For the strict C2 onboarding run, place the generated manifest at
`data/generated/applicants-v0.5.json` and use a dedicated synthetic PostgreSQL database.
The manifest has `version`, `as_of`, `seed`, and an ordered `applicants` list.
Each row has a unique `case_id` beginning with `synthetic-`, an `expected` policy
outcome, and `refs` for the card and liveness captures. Populate the synthetic cases'
encrypted OCR fields in that database and use the same image store and key to load
the capture references. The runner reads OCR through the app adapter. It uses an
isolated face gallery, one history window and an in-memory checkpointer.

The runner uses AI off and produces `ledger.csv`, `manifest.json` and a verified
`audit.jsonl`. The strict command reports failure for blocked core checks or outcome
mismatches. The output directory must be new. To repeat the early rule-check smoke:

```bash
uv run --directory backend python ../data/gen_c2_smoke.py ../data/generated/applicants-c2-smoke-v1.json
uv run --directory backend python ../eval/run_batch.py --manifest ../data/generated/applicants-c2-smoke-v1.json --output ../eval/reports/c2-smoke-repeat --allow-partial
```

The smoke uses fixture OCR fields. It measures #3, #8 and #10 through the real service
as a wiring check, with no OCR/vision metrics or pass-rate claims. Full L2 also needs
scripted retakes, the LLM-on ablation and the transaction leg.

The 500-case wiring run is generated and executed similarly:

```bash
uv run --directory backend python ../data/gen_applicants.py ../data/generated/applicants-v1.0.json
uv run --directory backend python ../eval/run_batch.py --manifest ../data/generated/applicants-v1.0.json --output ../eval/reports/l2-500-repeat --allow-partial
```

It writes `report.md` with the outcome matrix, per-attack Wilson 95% intervals, false
escalation, HITL rate and explicit blocked checks. Its published 24/11/2026 result is
[`results/l2-500-wiring-2026-11-24.md`](results/l2-500-wiring-2026-11-24.md). Do not remove
`--allow-partial` or call it the final L2 until the capture-backed input is available.

Rules (eval-plan §1.1): thresholds chosen on validation, reported on test; identity-disjoint
face data; every headline metric with a 95% CI; every run writes a manifest (dataset versions,
model versions, thresholds fingerprint, prompt versions, git SHA). Record each run in
`docs/logs/experiment-log.md`.

DOC-1 candidate verification, validation-only admission and artifact installation are documented in the [document classifier MLOps runbook](../docs/tech/document-classifier-mlops.md). The frozen [r03 result](results/doc1-r03-2026-12-04.md) includes full export parity, retained misses and the distinction between classifier confidence and quality-gated admission. The independent test remains reserved for D-038 L1.

DOC-1 independent L1 uses `eval/l1/document_type_test.py` with the frozen artifact/archive hashes and an isolated active evaluation registry. It never edits the serving registry, weights or cutoff. The [r03 independent result](results/doc1-r03-independent-test-2026-12-04.md) reports classifier metrics separately from quality-gated routing; its holdout is now opened and must not be reused as blind evidence for fixes informed by it.

Quality/routing verification with frozen DOC-1/r03 is `eval/l1/document_quality.py`. The v5
plan separates generic capture validity from supported-card quality; freeze source/configuration
before creating holdout and audit group/portrait/byte disjointness before inference. The runner
refuses output overwrite and verifies the freeze, artifact hashes and effective thresholds.
An isolated active evaluation registry and access record precede holdout image reads; results
are sealed and opened once through the logged guard. The now-opened 973-image holdout is
reported in [quality v5 results](results/quality-v5-2026-12-04.md), not available for retuning.
