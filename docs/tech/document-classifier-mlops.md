# Document classifier MLOps

Owners: M1 (data, model and miss analysis), Lead (registry, release and deployment), M2
(admission integration). This covers DOC-1 training and release for the course prototype.
The product brief and D-038 still apply. Classification identifies a supported specimen
family/side; it does not establish authenticity or make an account decision.

## Lifecycle and release evidence

1. Freeze development manifests, image hashes, lineage and the independent test archive.
   The trainer refuses test records and verifies development assets before fitting.
2. Freeze the run plan before optimizer steps. Fit train only; select epoch, temperature
   and confidence on validation. Retain weak results and the full epoch history.
3. Verify the exported ONNX graph, probabilities and routing against the selected trainable
   checkpoint and saved validation outputs. Use shared server preprocessing.
4. Create `freeze.json` once. It binds the model, calibration, provenance, source snapshot,
   model card, validation arrays and verification report by SHA-256.
5. Register a non-serving candidate under `DOC-1.candidates.<run>` in `models.yaml` and in
   the model/prompt registry. Top-level `run`, `stage` and `files` remain the serving pin.
6. Review the candidate and nominate one frozen model/threshold for controlled L1. D-038
   permits a sealed-test read only for the nominated `stage: active` run. Prepare that
   nomination in an isolated evaluation registry snapshot or release checkout; the deployed release keeps its previous
   pin until the release checks and review pass. Log the one test read through the registry.
7. Deploy the reviewed artifact and threshold together, then run a synthetic admission canary.
   Preserve the previous release and its threshold for rollback. Model loading fails closed.

A test result never changes the frozen model or cutoff. A test used to diagnose/fix a model
becomes development data and requires a fresh holdout. Registration is not deployment,
and successful export verification is not an independent accuracy result.

## DOC-1/r03 provenance and storage

The run plan is `data/manifests/doc1-r03-plan.json`. It fixes ImageNet EfficientNet-B0,
seed 20261203, first six feature blocks frozen, AdamW 0.001, 12 epochs, batch 32, CUDA FP16,
and validation-only selection. r02 is inference-only ONNX, so r03 starts from ImageNet.

The run uses visible Colab cells and the user's selected T4. It trains locally in
`/content/doc1-v4/runs/r03`; a notebook backup monitor copies completed checkpoints and
history snapshots to `MyDrive/Agentic_eKYC/DOC-1/r03/training` every 30 seconds. The development
ZIP, run plan, launch record and source snapshot are also backed up after user-authorized
Drive mounting. Copies are hash-verified and immutable. A backup error is reported in the
status cell; it never silently converts a training failure into success.

| Artifact | Purpose |
|---|---|
| `run.json` | Source/package/split hashes, seed, recipe, hardware and exact library versions |
| `history.jsonl` | Every completed epoch, validation loss/accuracy, elapsed time and actual optimizer-step count |
| `checkpoint-epoch-XX.safetensors` | Each new best model state, saved before the epoch is reported |
| `model.safetensors` | Selected raw model state for later training; no executable pickle |
| `model.onnx` | CPU inference graph with temperature scaling embedded |
| `validation.npz` | Numeric validation probabilities, labels and document/source groups |
| `validation-verification.json` | Confusion, coverage, confident errors, class/source breakdown, retained misses, grouped intervals and export parity |
| `run-plan.json` / `source.zip` | Original plan plus the actual dirty-source bytes and verification program |
| `model-card.md` | Intended use, data, selection results, limitations and operation |
| `freeze.json` | Write-once model/operating-point freeze and artifact hashes |

Weights, data, archives and generated raw logs stay outside git. Commit source, small manifests,
registry pins and the aggregate experiment report. The source-only notebook is `notebooks/document_classifier_r03_colab.ipynb` (also hash-verified on Drive). It has
no outputs, credentials or upload-widget tokens. A supplementary `environment-audit.json` records 735 installed distribution versions, the
GPU driver and the full SHA-256 of the ImageNet initialization file, without environment
variables or credential-bearing package URLs. It is hash-verified on Drive and locally.
The exact dirty source is retained because
a base Git SHA alone cannot reproduce uncommitted training code.

## Verification and registration

After the training subprocess exits successfully and writes `manifest.json`, run the frozen
v4 verifier through a visible Colab cell. It reads only the development package:

```bash
PYTHONPATH=/content/doc1-v4/source python eval/l1/doc1_v4_freeze.py /content/doc1-v4
```

The notebook installs that exact verifier by SHA-256 and runs its runtime copy. It checks every
validation row through ONNX on CPU, compares saved probabilities and routing, compares CPU
PyTorch/ONNX on 12 validation examples, and confirms that the final state equals the selected
best checkpoint. Numerical tolerance is maximum absolute probability error `1e-4`, with zero
argmax or confidence-routing differences. Grouped intervals resample whole documents (2,000
draws, seed 20261204). They describe validation selection uncertainty, not a new test result.
A zero-error bootstrap interval does not establish zero population error.

Verify a restored/downloaded release against the freeze hash recorded outside that folder:

```bash
uv run --directory backend python -m ekyc.checks.document.type_release verify \
  /absolute/path/to/DOC-1/r03 --freeze-sha256 <recorded-freeze-sha256>
```

Install a downloaded archive through a verified staging directory, using the separately recorded
archive and freeze hashes:

```bash
uv run --directory backend python -m ekyc.checks.document.type_release install \
  /absolute/path/to/DOC-1-r03-release.zip --weights-root /absolute/path/to/data/weights \
  --archive-sha256 <recorded-archive-sha256> --freeze-sha256 <recorded-freeze-sha256>
```

Installation rejects extra, duplicate, directory, traversal and symlink archive members. It
verifies the complete release before publishing a run folder, makes new files read-only,
accepts an identical retry, and refuses to replace a different or incomplete run. It changes
no registry or threshold.

The verification command reads no images or test data, changes no registry, and rejects file corruption,
missing evidence, symlinks, source/preprocessing drift (including crop and straightening),
recipe/calibration disagreement, non-finite parity errors, failed confidence rules and test
exposure. It also reloads the numeric validation arrays without pickle, recomputes decisive
errors/coverage, and exercises the server classifier for expected and opposite sides. Its returned file hashes include `freeze.json`; use them for the candidate pin.
Do not accept a newly computed freeze checksum as proof of a downloaded archive's origin.

The fast gate tests this verifier and candidate isolation without weights. `make test-train`
checks the immutable checkpoint writer in a separate Torch process. Run both gates when the
training or release implementation changes. Raw outputs are retained under ignored
`data/generated/` and the aggregate results go in the experiment log.

## Recovery

Mount Drive, verify the backed-up development archive against the run-plan hash, and restore
it into a new runtime directory. The recovery-only cell at the end of the source notebook
restores the development ZIP from Drive without another upload; it does not restart r03.
A restore rehearsal copied the development ZIP, epoch-8 checkpoint and exact trainer from
Drive into a disposable local directory and verified every SHA-256 while training continued. Verify `freeze.json` against its registry pin, then verify all
its files with the release command. `source.zip` preserves the exact modules used by r03;
the original development ZIP predates the checkpoint/provenance trainer update. Use the
frozen source snapshot when reproducing the run, not the old trainer from that archive alone.
Never overwrite r03, its plan, checkpoint, export or freeze.

Safetensors checkpoints contain model state only. Optimizer, AMP scaler and RNG states were
not persisted, so an interrupted r03 cannot resume exactly. Recover a best model for a new,
separately versioned warm-start experiment; do not call it a continuation of the same run or
combine its metrics with this run. Seeded settings do not establish bitwise replay across
hardware/library versions. The durable backup protects artifacts, not Colab runtime lifetime.

## Cutover and rollback

A release PR carries the frozen hash, model card, fixed operating point, L1 results and retained
misses. Update the top-level DOC-1 run/ONNX hash and `document_type` confidence in
`thresholds.yaml` together; remove that run from `candidates`. The threshold changes the policy
fingerprint. Keep class order and shared input transform consistent with the frozen source.
Copy verified files into a new `weights_dir()/DOC-1/<run>` folder before switching the release;
mount weights read-only. Rebuild the Triton repository from the same active pin when Triton is
used. Restart every process that can perform admission, including the API and check workers:
`PinnedModel` caches a model in-process, and upload admission also invokes the gates.

The non-serving canary program is `eval/l1/document_type_canary.py`: it checks local CPU
probabilities on 12 validation rows, all 656 validation admissions and existing development
demos. It separates quality retakes from document classification, retains the admission of
every classifier miss, and exercises wrong-side recovery, quality blocking on an empty frame,
controlled-output uncertainty and missing-model unavailability. The controlled uncertainty
probe is explicitly marked as fault injection, not natural unknown-document evidence.
It writes retained misses and a failing exit status; it cannot activate the candidate.

Before exposing traffic, use synthetic front/back, wrong-side, unrelated-document, uncertain
and degraded-capture cases. Check actual quality/type ordering, bounded recovery, review on
unavailable inference, and downstream blocking. Check missing/corrupt weights return errors,
never a pass. Record the deployment and canary in `docs/logs/change-log.md`.

Rollback restores the previous **model pin and threshold together**, restarts the same inference
processes, and repeats the canary. Keep the failed run and evidence for investigation. Do not
weaken quality, uncertainty or review behavior to preserve a headline completion rate.

## Operational monitoring

`eval/ops/document_admission_health.sql` provides aggregate read-only reports for the last
24 hours and preceding seven days. It separates persisted upload admission from onboarding
rechecks, groups by model version/threshold, reports routing codes, error/uncertainty counts,
prediction/confidence histograms, and warm p50/p95 latency with cold loads counted separately.
It returns no owner/case/capture IDs, image references or OCR fields. Malformed files rejected
before a capture is persisted are outside these counts; use HTTP 422 metrics for that stage.
The query was exercised against disposable PostgreSQL 18 with synthetic routing/latency rows.

Run it through a read-only DB role using the deployment's database connection. Monitor sample
counts and normalized rates, not raw counts across unequal windows. Treat missing/corrupt
models or unavailable inference as operational failures requiring investigation. Changes in
unknown/uncertain rates or confidence histograms are distribution-change signals, not measured
accuracy or fraud prevalence. Review consented/allowed labels before concluding the model
has degraded. Never send images or identity fields to monitoring services or the LLM.

Production alert delivery and quantitative warning budgets require the deployed environment
and a representative operational baseline. They are not claimed by a local SQL rehearsal.
Actual-device holdout results, production traffic validation and a release deployment remain
separate gates; synthetic validation cannot establish them.

## Independent evaluation status

The first user-authorized r03 test measured the frozen model and 0.902 cutoff once: [v4 report](../../eval/results/doc1-r03-independent-test-2026-12-04.md). Strong classifier results exposed excessive quality retakes. That dataset is now opened regression data.

Quality v5 uses generic capture quality (#14), type/side (#13), then detailed supported-card
quality (#1). Labels distinguish basic capture validity from supported-card usability and use
known reference damage rather than quality-gate output. New development data informed quality
changes; code, effective configuration and criteria were frozen before creating the new
holdout. Metadata-only screening removed overlapping groups and repeated image bytes before
inference. The final 973-image / 102-group holdout was scored and opened once, with all seven
budgets passing. Twenty action mismatches remain, none ready: [quality/routing result](../../eval/results/quality-v5-2026-12-04.md).

All 17 protected classifier files and 12 frozen flow sources remain unchanged. The worktree
now prepares r03/.902 as a coupled release configuration; it does not change a running deployment.
`data/manifests/document-quality-v5-flow-freeze.json` binds the complete effective threshold object,
source and classifier hashes. The screening audit retains every exclusion and original manifest.
Raw observations, protocol and exact source snapshots remain under ignored evaluation reports;
small aggregate results and manifests are committed with the code. The immutable r03 manifest
still records training-time test exclusion. Current access is recorded separately in the test-read
log, without rewriting weights or their provenance.

Monitoring now includes `capture_quality` and records the last applicable quality stage/version/
threshold on upload outcomes. SQL was rehearsed with synthetic rows on disposable PostgreSQL 18.
Representative phone captures with human quality labels, release review, deployment canaries and
an operational monitoring baseline remain required before claiming real-world readiness. The new
holdout is now opened; behavior tuning based on its misses requires another independent set.
