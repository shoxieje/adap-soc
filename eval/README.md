# eval: the final checkpoint (L1 + L2 + L3)

**Owners:** M2 (L2 batch runner, L3 safety suite, report generator); M3 (shared L1 metrics
harness `backend/ekyc/eval/metrics.py`: false-alarm rate at fixed recall, bootstrap 95% CIs;
**built**); each component owner (their L1 benchmark). Plan: `docs/tech/eval-plan.md`.

| Command | What | Status |
|---|---|---|
| `make eval-l3` | C2 safety: schema, policy, reviewer and investigator guards, bilingual red team, LLM input firewall, roles, audit chain | Built: 160-case red team (`safety-v1`), 150 firewall cases + 30 reviewer-output cases |
| `make eval-l1 CHECK=<name>` | One L1 benchmark (names in `eval/l1/run_all.py`) | Built |
| `make eval-l1-all` | Every L1 benchmark for `PART` (default `val`); a benchmark without data or harness is listed as a gap | Built; #11, #11b, #12b have no data on the team machines |
| `make eval-l2 SET=applicants-v2.0-validation` | Both L2 legs: the labelled applicants through `ekyc.service`, then the transaction replay | Built (transaction leg: `val` only) |
| `make final-checkpoint SET=<set> [PART=test]` | L1 + L2 + L3, one `report.md` from `eval/final_report.py` | Built |

Every target writes under `eval/reports/$(RUN)/` (default `checkpoint-$(PART)`, git-ignored):
`l1/`, `l2-onboarding/`, `l2-transactions/`, `l3.xml` and the combined `report.md`. `PART=val`
is the rehearsal: validation rows and validation identities, nothing sealed is read. `PART=test`
runs once, at the final checkpoint; the transaction replay stays on validation and AML's test
result opens through `read_sealed` (D-038). Where the document or Vietnamese-face data lives outside
`data/`, pass `DOC_DATA=<folder>` and `VI_FACES=<folder>`.

**L1.** One script per benchmark under `eval/l1/`, each reading only its `--part` and the
operating points in `thresholds.yaml` (nothing is tuned there), except `face_match.py`, which
chooses its cut on the tuning identities and reports it on validation (D-029): `forgery.py` (#4, whole-document
bootstrap), `person.py` (#6 LIVE-1 against MiniFASNetV2, #7), `ocr.py` (#2 on fresh specimens
against Tesseract `vie+eng` given the same straightened, watermark-suppressed card; needs `tesseract` and `data/weights/tesseract/`), `blacklist.py` (#8
seeded variants against exact match), `face_match.py` (#5, #9), `document_type.py` (#13),
`document_quality.py` (#1/#14), `aml.py` (#12); #3 is its unit tests.

L1 #12 (AML detector vs B1, with 95% CIs): `uv run --directory backend python ../eval/l1/aml.py` (harness `ekyc.risk.aml.l1_run`; the validation part only, `--part test` is refused: the test result opens through `ekyc.registry.read_sealed`). Writes `eval/reports/<run_id>/summary.json` and `report.md` (git-ignored). The test result of row 12 is not built yet: at the final run it is written once as a `*.sealed.json` for the active `aml-1` run and opened only through `read_sealed`, which logs the read (D-038).

**L2 onboarding.** `data/gen_applicants.py --split validation|final` renders the applicant set
(500 cases: specimen cards with the MẪU / SPECIMEN watermark, a selfie and liveness frames per
attempt, faces from the split's identities, screened so each has exactly one detectable face).
`eval/run_batch.py --set <folder>` ingests every capture into a temporary encrypted image store
and runs each attempt through `run_onboarding`, the API's path, with an isolated face gallery,
an attempt counter and an in-memory checkpointer, AI off. It writes `ledger.csv`,
`checks.jsonl`, a verified `audit.jsonl`, `manifest.json` and `report.md`: the outcome
matrix, catch rate per attack (Wilson 95%), genuine false escalation and rejection (identity
bootstrap), per-variant results, latency per check, OCR field accuracy and the leave-one-check-out
ablation. The run fails if a rule-based attack gets through or a check only errored.

**L2 transactions.** `eval/run_transactions.py` replays the IBM AML part day by day through
`service.replay_aml_windows`, joins labels afterwards, runs the investigator on alerts (LLM
off) and checks every note's provenance, that the agent holds no lock tool, the audit chain and
score drift.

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
