# Model & prompt registry

> Source of truth for what runs. Update on every change; log runs in the [experiment log](../logs/experiment-log.md).
> Licence: ✅ confirmed in our 2026-11-10 search; ⚠️ check the official model card / repo before use. All non-commercial licences are acceptable only for an academic project.

## Models
| ID | Model | Used for | Train / reuse | Licence | Threshold (`thresholds.yaml`) | Owner | Active run (D-038) |
|---|---|---|---|---|---|---|---|
| LLM-1 | **Claude Opus 5.5** (`claude-opus-5-5`): demo and final checkpoint. **Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite`): configured for nightly runs. Development: each member's own choice. D-009 | Planner, explainer, investigator | API, no fine-tune | Provider ToS | n/a | M2 | — |
| DOC-1 | EfficientNet-B0, three classes: specimen front, specimen back, other document; temperature-scaled ONNX | #13 supported document family/side, independent of forgery | Fine-tune, own watermarked specimens + public mock negatives | torchvision BSD; existing research-data licences | confidence 0.902, frozen; otherwise abstain | M1 | DOC-1/r03 (configured in this worktree; deployment pending; [quality/routing evidence](../../eval/results/quality-v5-2026-12-04.md)) |
| CAPQ-1 | OpenCV contrast, focus, noise, clipped glyphs and detail-obscuring glare; an available quad selects the photometric ROI without requiring supported-card geometry (`capture_quality.py`) | #14 generic capture quality before document recognition | Code | ✅ OpenCV Apache-2.0 | 0.5, frozen with `QG-1/r02` | M1 | `capture-v1` |
| QG-1 | OpenCV canonical-resolution Laplacian variance, interior bright blobs adjacent to print, and ID-1 card quad detector (`checks/document/quality.py`, `card_detect.py`) | #1 supported-card quality after document recognition | Code | ✅ OpenCV Apache-2.0 | 0.5 (`QG-1/r02`); unchanged numeric cutoff | M1 | `opencv-v3` |
| OCR-1 | PaddleOCR PP-OCRv3 DBNet (`det.onnx`, `monkt/paddleocr-onnx` @ `7b02d0a3`) + VieSVTR v7 Vietnamese single-pass CTC (`viesvtr_v7.onnx`, `ngocthua830/viesvtr` @ `61bcfb92`, 229-char VietOCR vocab) on onnxruntime (`checks/document/ocr.py`, `data/download/ocr_models.py`) | #2 OCR | Reuse | ✅ PaddleOCR Apache-2.0; ⚠️ VieSVTR CC-BY-NC-4.0 (academic use) | 0.75, grey [0.60, 0.75] (`OCR-1/r01`) | M1 | `ocr-1/ppocrv3-viesvtr-v7` (SHA-256 `ee40e800…b935`, `da8dc9ca…6b5e`) |
| OCR-B0 | Tesseract with `vie` traineddata | #2 baseline (named in the brief) | Reuse | ✅ Apache-2.0 | — | M1 | — |
| FRG-1 | EfficientNet-B0, ImageNet weights + temperature scaling (`checks/document/train.py`, ONNX + safetensors). Runs `FRG-1/r01`–`r04`; `FRG-1/r03` served with card quad straightening (`checks/document/forgery.py`, `card_detect.py`) | #4 forgery / recapture | **Fine-tune** on `forgery-split v2` (SIDTD + synthetic edits + simulated recaptures) | ✅ torchvision weights BSD | 0.2892, hard 0.9988 (`FRG-1/r03`, val APCER 5% / BPCER 0.1%) | M1 | `FRG-1/r03` (`active` in `ekyc/models.yaml`, SHA-256 `08189476…7830`) |
| FACE-1 | InsightFace `buffalo_l`: SCRFD `det_10g` (faces + 5 landmarks) and ArcFace `w600k_r50` (512-d, aligned on the landmarks), on onnxruntime (`checks/person/faces.py`; `data/download/face_models.py`) | #5 face match, #9 duplicates; faces, head pose and identity continuity in #6 | Reuse | ⚠️ **models non-commercial research only** (academic use) | #5 0.2925, grey [0.1928, 0.2925]; #9 0.6046, grey [0.3751, 0.6046] (D-044; FACE-1/r01, r02) | M1 | `insightface/buffalo_l` (SHA-256 `5838f7fe…5b91`, `4c06341c…9e43`) |
| LIVE-1 | EfficientNet-B0, ImageNet weights, fine-tuned on CelebA-Spoof (`checks/person/train_spoof.py`, ONNX with softmax and temperature), on a 2.7x face crop, 224 x 224 RGB (`spoof.Live1`); plus the challenge verified on the recorded clip from the head pose of FACE-1's landmarks, and identity continuity by ArcFace (`checks/person/liveness.py`, `challenge.py`, D-035). MiniFASNetV2 (`minifasnet/v2`) stays as the L1 baseline | #6 liveness | **Fine-tune** on CelebA-Spoof train (all 93 shards); cut-off on 4 CelebA-Spoof test shards outside the golden set + code | ⚠️ CelebA-Spoof non-commercial research (academic use); ✅ torchvision weights BSD | passive 0.8187 (`LIVE-1/r02`, golden val APCER 7.1% / BPCER 6.3%); challenge bounds in `challenge.py`, stated rules, not measured (D-036) | M1 | `LIVE-1/r02` (`active` in `ekyc/models.yaml`, SHA-256 `9c43c204…4c3f`) |
| DF-1 | CommunityForensics ViT-S 384 (Park & Owens, CVPR 2025), an AI-generated-image detector trained on 4,803 generators, its published ONNX at commit `ac6ee457` (`checks/person/deepfake.py`) | #7 deepfake, report-only | Reuse | ✅ MIT | median p(generated) **TBD**, report-only (R2b) | M1 | `communityforensics/vit-s-384` (SHA-256 `a42c7d74…8ba1`) |
| TXN-1 | XGBoost + TreeSHAP | #11 fraud detector (offline) | **Train** on PaySim; L1 only | ✅ Apache-2.0 / MIT | operating point in the L1 run config, not `thresholds.yaml` **TBD** | M3 | — |
| TXN-1b | XGBoost + TreeSHAP | #11b fraud benchmark on IEEE-CIS | **Train**; L1 only; data never redistributed | ✅ Apache-2.0 / MIT | operating point in the L1 run config **TBD** | M3 | — |
| CAP-1 | MediaPipe Face Landmarker (`@mediapipe/tasks-vision` 1.1.1, `face_landmarker.task` float16 v1, SHA-256 `64184e22…bc9ff`), in the browser, runtime and model served from our origin (`frontend/scripts/fetch-mediapipe.ts`) | Live selfie guidance (face count, size, position, head pose from the transformation matrix, light on the face, eyes open) and the liveness prompts; the card's back step also asks it once whether a face is printed on the card. **Not a check** (D-033, D-035) | Reuse | ✅ library Apache-2.0; ⚠️ check the model card | hint thresholds in `faceHints.ts` / `liveness.ts`, not `thresholds.yaml` (UX only) | Lead | — |
| CAP-2 | Own card detector and quality measures (`frontend/src/components/Onboarding/camera/`): Sobel + oriented Hough + quad scoring for the corners; sharpness (normalised Tenengrad), exposure and glare on the straightened card; QR via the browser's `BarcodeDetector` for the side check | Live card guidance hints + best-frame auto-capture. **Not a check** (D-033) | Code | ✅ own code | hint thresholds in `cardHints.ts` (UX only) | Lead | — |
| AML-1 | Graph features (pandas, NumPy CSR graph) + velocity rules → XGBoost + TreeSHAP. Served: **r04**, 71 inputs: the per-account features over a 3-day window (the day and the 2 before), graph features and the velocity rules; XGBoost JSON, TreeSHAP by `pred_contribs`. r04 beats r02 (1-day window, 42 inputs) under the same protocol: recall at FAR 0.1% +3.0 points, AP 0.604 vs 0.573 (AML-1/r04 in the experiment log). The replay passes it the 2 days before each day | #12 AML detector (live, top priority) | **Train** on IBM AML HI-Small | ✅ | `c1_threshold` 0.0529 in `ekyc/models.yaml`: score at validation false-alarm rate 0.1% (T1), recall 61.2% (D-052) | M3 | aml-1/r04 (active in `ekyc/models.yaml`, SHA-256 `69eaeb75…ee06b`) |
| AML-1b | XGBoost on Elliptic's node features | #12b AML graph benchmark | **Train**; L1 only | ✅ | operating point in the L1 run config **TBD** | M3 | — |

## Frozen document release

`models.yaml` pins the release configuration prepared for review. The r03 pin and 0.902 cutoff are prepared
together in this worktree; no running deployment was switched. Non-serving candidates, when
present, neither serve requests nor open sealed test results.

| Run | Model SHA-256 | Freeze SHA-256 | Validation operating point | Evidence |
|---|---|---|---|---|
| DOC-1/r03 | `72235e27f6361d8ab506d9be47a35610defb1db0f461603bdfe1b5ed23c979f2` | `ed6b81b14d8546114edd69d75ab8d6a7597bbed856fc018d8d960263bf0e66a9` | temperature 1.1969315960759683; confidence 0.902; 643/656 decisive, 0 confident errors | [r03 result](../../eval/results/doc1-r03-2026-12-04.md), [MLOps workflow](document-classifier-mlops.md) |

r03 completed 12 T4 epochs; epoch 12 was selected by the frozen validation-loss rule. Its weights,
temperature, classifier preprocessing and 0.902 cutoff remain unchanged. The first 800-image
independent test exposed excessive quality retakes and is now opened regression data:
[v4 result](../../eval/results/doc1-r03-independent-test-2026-12-04.md). Quality/routing changes
were developed on fresh reference-audited data, frozen, then measured once on a new disjoint
973-image holdout. All preset budgets passed; [results and remaining mismatches](../../eval/results/quality-v5-2026-12-04.md).
These synthetic/public-mock results do not establish actual-phone or real CCCD performance.

## Prompts
Store the text in `backend/ekyc/agent/prompts/<name>/vN.md`. Never edit an active version in place.

| Prompt | Version | Model | Purpose | Hard rules | Status |
|---|---|---|---|---|---|
| planner_system | v1 | LLM-1 | Plan the checks: a `PlannerPlan` with every remaining check once, in order, or one `finish` | Output schema only; no outcome language | Implemented, live eval pending |
| reviewer_explanation | v1 | LLM-1 | Select check-status lines and optional score or threshold quotes for staff | Closed schema; all non-passing checks represented; each quote must match its source field; server renders and marks AI-selected summaries | Implemented, live eval pending |
| investigator_system | v2 | LLM-1 | Summarize typed AML investigation facts and reasons in Vietnamese | One or two sentences, at most 300 characters. Check exact number provenance, accounts, currencies, grounded negations and per-reason direction. Call a directed reason a model factor and only a null-direction one a rule; no guessed conversion direction, no judging adjectives. No tools, arithmetic, verdicts, causes or actions. A failed check leaves the summary empty | Implemented (M3). Live 2026-12-08, 8 production alerts: 8/8 accepted; 2 called model factors rules, 1 guessed a conversion direction, 1 said "lớn" (the added line addresses these) |
| assistant_system | v1 | LLM-1 | Choose read-only tools and answer from current-turn evidence in the language of the latest reviewer message | Use the context language cue when supplied. Consult the legal outline and read plausible provisions before stating the corpus has no regulation on a topic. Cite provisions in readable form ("Điều 28 khoản 1 Luật PCRT") and localize grounded dates and figures. When cards or tables carry the figures, give one or two takeaways without restating them; tool results reach the model rounded for reading (four significant digits, whole units for amounts from 1,000), and the number guardrail grounds that rounding against the raw result. Use typed `decline` for the whole request if any part is unsafe or out of scope. Describe capabilities only when the whole message is a greeting or capability question | Active |
| assistant_title | v1 | LLM-1 | Title an assistant conversation from its first question, in Vietnamese, at most 60 characters | The question goes in as typed data (`question`), only when it holds no personal data and was not blocked. The title passes the assistant output guardrail (numbers from the question only, no PII, no verdict or action wording); else the question cut to 80 characters | Active |


## LLM cost per session (fill in after the first runs)
Every `llm.call` log line carries `gen_ai.request.model`, `gen_ai.usage.input_tokens`,
`gen_ai.usage.output_tokens` (thinking included) and `cost_usd`. Prices live in
`backend/ekyc/agent/prices.py`: Gemini 3.1 Flash-Lite $0.25 in / $1.50 out per 1M tokens, standard
tier ([source](https://ai.google.dev/gemini-api/docs/pricing), read 2026-11-25). A model without a
price logs `cost_usd: null`.

Spend is capped. `app/llm.py` wraps the provider in `BudgetedLLM`: every call adds its cost to
the `llm_spend` row of the UTC day (all processes share it; the pipeline reset keeps it), and once
the day reaches `LLM_DAILY_BUDGET_USD` (default $0.10) no call goes out and each flow takes its
deterministic fallback. A model without a price in `prices.py` is never called.

| Flow | Avg in tok | Avg out tok | Calls | Est. cost |
|---|---|---|---|---|
| Onboarding planner | | | | |
| Reviewer explanation | | | 1 per HITL case | |
| Investigation | | | 1 per alert | |
| **Final L2 run (500 applicants)** | | | | budget **TBD** |

## Change rules
- A prompt or model change merges only when the L3 suite is 100% green **and** an eval run matches or beats the active version.
- Every `CheckResult` carries `model_version`; every run manifest pins model and prompt versions.
