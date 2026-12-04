# Document admission

Owners: M1 (DOC-1 and quality), M2 (service, policy and case lifecycle), Lead (capture API and wizard).

The supported document is the project's own watermarked specimen layout, front and back.
DOC-1 does not authenticate a document or establish support for actual Vietnamese citizen cards.
A supported-looking forgery must still reach #4. No images or OCR fields enter the LLM during admission.

## Server flow

`POST /captures/card/{side}` and the demo card route store the original frame and run three
deterministic stages, stopping at the first non-pass:

1. #14 `capture_quality` checks generic pixel validity: blank/noisy frames, severe blur, low
   contrast, clipped print and glare obscuring detail. It does not require an ID-card shape.
2. #13 `document_type` recognizes the supported family and expected side. A clear unsupported
   document goes directly to replacement; low confidence abstains; technical errors stay errors.
3. #1 `quality_gate` checks supported-card geometry, coverage, focus and detail-obscuring glare.
   It runs only after the family and side pass.

The response includes `CardAdmission`. Its `quality` field holds the last applicable quality
result: generic capture quality for unsupported/uncertain documents, or detailed supported-card
quality after a supported result. `document` is absent if the generic capture gate stopped first.

| action | Meaning | Wizard |
|---|---|---|
| ready | Usable, supported family and expected side | Advance |
| retake | Blur, glare, framing, no card, or wrong side | Specific correction, explicit retry |
| unsupported | Confidently another document family | Request a supported replacement; no fraud verdict |
| uncertain | Insufficient classification confidence | Retry or send to human review |
| unavailable | Check/model error | Technical retry or review; no applicant retry consumed |
| review | Recovery budget spent | Send to human review |

Failed admissions are persisted inside `once()` so replaying an idempotency key neither creates
an image record twice nor spends another attempt. A `FOR NO KEY UPDATE` user lock serializes
the per-owner, per-side count. Consecutive retakes/uncertainties in 24 hours share
`quality_per_step`; a ready capture resets the count. Unsupported documents and outages do
not consume it. Capture retries use a new key; network retries reuse the first key.

The onboarding service independently runs #14, #13, then #1 before OCR, forgery or
biometrics. A non-pass gate ends graph execution and the deterministic policy handles the
partial results. Skipped required checks remain missing, never pass. Model errors go AMBER.
Policy v3 returns `DocumentRequest.kind = retake | unsupported | uncertain` for recoverable
inputs, bounded by `card_retakes`; exhaustion goes AMBER. Existing hard failures remain RED.

An applicant can submit available card captures with `review_requested=true`, without collecting
another side or a selfie. Ownership checks and idempotency still apply. The worker always sends
this to HITL (or RED if there is a hard failure), never activation. A request for review is logged
in the policy trace. The public session includes `card_retakes` so repeated polling does not
discard newly captured replacement images. AML is unchanged.

## DOC-1/r02 evidence

EfficientNet-B0 from ImageNet, first six feature blocks frozen, final blocks and a three-class
head fine-tuned for three epochs; AdamW 0.001, batch 24, seed 20261203, Apple MPS. Inputs are
320×224 RGB with ImageNet normalization. Temperature and confidence cut-off are chosen on
validation only. Classes: `specimen_front`, `specimen_back`, `other_document`. Low confidence
abstains; malformed output or missing/hash-mismatched weights is an error.
The scalar score is support for the expected side (`higher_is_safer`); per-side evidence
also records the recognized class and its confidence. A confident unsupported class does
not appear as a high support score to a reviewer.

Training: 1,120 images; validation: 280. Own generated documents are grouped by seed;
public mock negatives (DLC, SIDTD, FantasyID and IDNet) use the frozen forgery manifest's
train/validation split and document IDs. Every generated class carries the same visible
specimen watermark. Supported fronts and own non-ID cards balance portrait presence, using
public synthetic portraits with disjoint document groups. Test rows/images were not used for fitting, selection or evaluation.

Training validation and a separate pass through the real server crop, pinned ONNX and encrypted
image loading both classified all 280 validation images correctly: 40 front, 40 back and 200
other documents. At confidence 0.8 all 280 were decisive. All 56 existing development demo captures (28 fronts with public-research portraits and 28 backs)
also pass the actual quality-and-type admission path. These demos are development checks, not
an independent test set.

These are selected validation figures, not independent test results or real CCCD accuracy.
The same specimen layout appears in training and validation; no phone/device holdout, broad
unknown-document set, or reliable out-of-distribution rejection has been established. More
epochs on these examples are not evidence of improvement.

Weights: `data/weights/DOC-1/r02/model.onnx`, SHA-256
`d2a3cc2334a3a62237b2c263ed2b73120f52023b155d6223a3242b39bb587d1d` (ignored by git).
The training manifest/report and model live together under that run folder; the full data
manifest and raw logs remain ignored under `data/generated/`.

The data/training preparation commands and the frozen independent evaluation
protocol are in [DOC-1 v4 preparation](document-type-v4.md). The r02 numbers above are
historical development evidence. The frozen r03 model and unchanged cutoff were measured on
the v4 test; [results](../../eval/results/doc1-r03-independent-test-2026-12-04.md) exposed the
quality-gating usability problem. The fresh [quality v5 holdout](../../eval/results/quality-v5-2026-12-04.md)
now verifies the corrected flow. The worktree prepares the tested r03/.902 bundle; deployment
and actual-device validation remain separate steps.

## Quality and routing correction

The earlier glare heuristic treated diffuse bright matte substrate as glare. `opencv-v3`
counts interior clipped-bright regions with adjacent dark neutral detail; edge-connected bright
substrate does not count as a specular obstruction. Both quality cutoffs remain 0.5. The new
`capture-v1` gate precedes recognition; ID-specific geometry follows it. Unknown layouts no
longer need to pass supported-card geometry before the server can request a replacement.

The [quality v5 plan](../../data/manifests/document-quality-v5-plan.json) separates generic capture
validity from supported-card quality. Labels come from clean reference print and known causal
damage masks/blur, rather than the quality gate being evaluated. All generated images are
watermarked. The development audit records assistant review; these are not human-adjudicated
phone captures. The gate, routing, effective configuration and acceptance budgets were frozen
before creating the new holdout. Exact development duplicates and repeated holdout image bytes
were screened before inference; the raw data and every exclusion remain recorded.
Fresh development (612 images) and the screened holdout (973 images / 102 groups) passed all
seven budgets. Holdout supported readiness was 299/304; clear unsupported routing 192/192;
degraded supported retakes 300/301. Twenty action mismatches remain, none ready. See the
[full results and limitations](../../eval/results/quality-v5-2026-12-04.md).

Use a fresh dataset/run path: generators and training refuse to overwrite an existing run.
Provision the pinned weights before serving; `prepare_triton_models.py` includes every active
ONNX pin, including DOC-1. Missing weights safely produce `unavailable`/AMBER.

## Next training round

Prepare more varied, permitted data before using Colab: phone captures of watermarked
specimens across devices/lighting/backgrounds; supported-looking non-ID cards; unseen public
mock document layouts; and edited/recaptured supported specimens that must still reach #4.
Separate documents, capture sessions and devices across training, validation and independent
evaluation. Keep the watermark balanced across classes. Measure wrong support, wrong side,
abstention, genuine retakes and end-to-end false escalation alongside classification accuracy.
Freeze the protocol and choose thresholds on validation; preserve test for the release check.
Run Colab through visible notebook cells, export ONNX and verify server-path parity before
considering a new pin. A larger backbone is a challenger only after miss analysis shows a need.

## Verification

`make check`: backend lint/types, 2,678 unit/safety/evaluation tests, frontend lint/types and
102 frontend unit tests. The latest focused API integration run uses disposable Postgres:
9 tests cover admission persistence, unsupported routing before supported-card quality, ownership,
idempotency, partial review requests and session reruns. Four browser tests cover unsupported, uncertain and unavailable
feedback plus preservation of replacement captures and the original selfie across polling.
Five development canaries using the configured default registry and real r03 model also pass;
no classifier injection was used. The updated aggregate monitoring SQL passes with all three
stages on synthetic PostgreSQL 18 fixtures. The earlier frontend production build passed.

The full `make test-train` gate now passes after three narrow typing corrections in
`train_spoof.py` (module children iteration, obsolete ignore removal, ONNX tuple input).
Training behavior and model pins are unchanged. See the DOC-1 data preparation protocol
in [DOC-1 v4 preparation](document-type-v4.md) for the broader frozen dataset and Colab preparation.
