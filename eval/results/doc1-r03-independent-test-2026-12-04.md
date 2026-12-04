# DOC-1/r03 independent test — hold release for quality gating

The controlled test measured all **800 images / 260 document groups** after the model and
operating point were frozen. No fitting, threshold search or model comparison was performed.
r03 and confidence **0.902** are unchanged; temperature **1.1969315960759683** remains embedded
in ONNX. The configured serving pin remains r02 at 0.8. [Full aggregate evidence](doc1-r03-independent-test-2026-12-04.json).

**Recommendation: do not promote the flow yet.** The classifier performs well on the usable
holdout, but the quality gate sends most nominally usable captures back for retakes. Further
classifier fine-tuning is not the first priority.

## Classifier results

The primary cohort was declared before opening the test: **740 nominally usable images**.
The remaining 60 deliberately degraded captures are a separate quality challenge.

| Metric | Nominally usable, n=740 | All images, n=800 |
|---|---:|---:|
| Top-1 correct | 733/740 — **99.05%** | 785/800 — **98.13%** |
| 95% document-bootstrap interval | 97.82–100% | 96.83–99.20% |
| Decisive at 0.902 | 681/740 — **92.03%** | 723/800 — **90.38%** |
| Coverage 95% interval | 89.62–94.13% | 88.09–92.48% |
| Confident misclassifications | **0/681** | **3/723 — 0.41%** |
| Other documents falsely recognized as supported | **0/380** | **0/400** |

The three confident errors are cropped supported specimens called “other”: one front and two
backs, across two document groups. Confidence values are 0.978, 0.954 and 0.928. The quality
gate intercepted all three for retakes; none advanced. All 15 top-1 errors and their routes
are retained in the JSON report. The seven usable-image errors are fronts called “other,”
all below the confidence cutoff.

The unseen **IDNet CA family: 120/120 correctly classified as other**, 118 decisive. Previously
unused public documents: 80/80 correct and decisive. These are limited synthetic/research
cohorts, not evidence of universal unknown-document rejection. Zero observed false supports
do not establish a zero population error rate; zero-event bootstrap intervals are degenerate.

## Flow results: quality is the blocker

| Measure | Result | 95% document-bootstrap interval |
|---|---:|---:|
| Quality retakes on nominally usable captures | **623/740 — 84.19%** | 80.55–87.31% |
| Supported usable sides reaching ready | **12/360 — 3.33%** | 1.69–5.00% |
| Deliberate quality challenges detected | **54/60 — 90%** | 83.33–96.67% |
| Quality challenges passing quality | **6/60 — 10%** | 3.33–16.67% |
| Degraded captures reaching ready | **0/60** | Zero-event interval not a risk bound |

The nominal supported sides produced **343 retakes, 5 uncertain results and 12 ready results**.
Nominal other documents produced **280 retakes and 100 unsupported results**. All 120 unseen
CA documents were retaken before classification could return unsupported, despite the raw
classifier recognizing them correctly. This reproduces the user's original flow concern.

Across all 800 captures, quality failure codes were **601 glare, 31 blur and 45 crop**.
The flat profile alone had 178/180 quality retakes, all glare. The six missed quality
challenges were other documents subsequently marked unsupported, so none reached ready.
No inference outages occurred.

These are **nominal quality labels from a renderer**, not adjudicated real-device false-reject
rates. The mismatch still blocks a usability claim and needs investigation before promotion.

## Read-only failure analysis

Three representative glare failures were inspected: a generated front, generated back and
an unseen-family public mock. Upload and decoded pixel arrays matched exactly, with no EXIF
normalization, ruling out upload normalization for these examples. Each had coverage score
1.0 and blur score 1.0, but glare score 0.0; measured glare ratios were **9.81%, 16.93% and 7.63%**.

The inspected generated captures contain readable print and diffuse bright card regions,
without the renderer's explicit glare patch. The held-out renderer applies a stronger smooth
illumination gradient and clips bright pixels. The current median-relative white-blob detector
can treat bright substrate as glare. The evidence supports a **glare heuristic/calibration
and synthetic exposure/label mismatch**, rather than a classifier failure. Three examples
are not a full human quality audit. No implementation or parameter was changed during analysis. On all 123 images where the
admission path reached classification, its predicted labels and confidence values matched
the isolated classifier exactly (zero label mismatches, zero confidence difference).

## Provenance and integrity

- ONNX: `72235e27f6361d8ab506d9be47a35610defb1db0f461603bdfe1b5ed23c979f2`.
- Freeze: `ed6b81b14d8546114edd69d75ab8d6a7597bbed856fc018d8d960263bf0e66a9`.
- Test archive: `d1963d88305854bac0d5955fa787f1350025d7fc27c63b61a05ba796b0af7929`.
- Sealed result: `b36fd279142754337856160de16781e4c94263f78ca1fe4c7587ca3f3c877c07`.

The immutable protocol, input-access receipt, isolated active evaluation registry, threshold
snapshot, per-capture scores and source hashes are under
`eval/reports/doc1-r03-test-2026-12-04/` (ignored). The result was opened once through
`ekyc.registry.read_sealed`, recorded in `docs/logs/test-reads.md`. No serving pin changed.
Model files, source, dataset archive and threshold configuration were verified unchanged.

Intervals use 1,000 seeded resamples of complete documents through the shared metrics harness.
Classifier-only CPU decode/preprocessing/inference median was 37.27 ms, p95 44.89 ms on this
local machine. These are not deployment latency measurements. The full measurement took
67.44 seconds; the classifier and actual quality-first admission were measured separately
with the same frozen model, without injected outputs.

## Next

1. Keep r03 and its cutoff frozen. Hold promotion of the new flow.
2. Audit quality labels and repair glare handling using **fresh development captures** of
   watermarked specimens and allowed mock documents, with human readability labels. Include
   bright matte cards, real specular occlusion, clipping, blur and partial framing.
3. Revisit routing: basic file/image validity first, document family/side recognition, then
   family-specific quality. A clearly unsupported document should get replacement guidance
   rather than an endless retake caused by ID-card-specific quality assumptions.
4. Fix acceptance and review-rate budgets before measuring a new document/session/device-
   disjoint phone holdout. Only after that should a reviewed staging release and monitoring
   rollout be considered.

The current holdout has now been opened. If these cases guide fixes or tuning, retain it as
development/regression evidence and create a **fresh independent holdout**. No real-citizen-ID
or production generalization claim follows from this synthetic/public-mock test.
