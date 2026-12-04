# checks/document: group A

**Owner:** M1.

#14 generic capture quality (`capture-v1`, no ID-shape requirement), #13 document family/side (DOC-1 EfficientNet-B0; supported specimen front/back vs other; uncertain results abstain), #1 supported-card quality (`opencv-v3`, blur / detail-obscuring glare / crop / card present), #2 OCR (PaddleOCR PP-OCRv3 DBNet +
VieSVTR v7 on the 229-char VietOCR vocab; Tesseract `vie` is baseline B0), #3 CCCD format and
ID-number rules (architecture §4.1: no official checksum; structure from Circular 59/2021/TT-BCA,
verify against the text), #4 forgery / recapture classifier (fine-tuned, D-018; training:
`train.py`, D-038).

**Contract:** one `CheckResult` per check. #3 emits `hard_fail` on an ID-number rule violation
(policy R1), `fail` on an expired card alone (R6, AMBER) and `error` on a missing or unreadable
field; dates are checked against `CheckInput.as_of`, the capture day. Low OCR field confidence is
`grey` on #2; it and an unreadable field let policy ask for a retake (R1b), using a `"lighting"`
hint when a non-`pass` #1 emits `GLARE`, `GLARE_DETECTED`, or `GLARE_*` (otherwise `"frame"`).
Fields reach the LLM only as typed data, masked (last 3 digits of the ID).

Admission (#14, then #13, then #1 only for a supported family/side) is enforced on upload and again in the onboarding service before OCR, forgery or biometrics. Severe generic capture failures need a retake; clear unsupported types need replacement; low-confidence types abstain. See [document admission](../../../../docs/tech/document-admission.md) for routing, training commands, weights and measured limits.

`type_features.py` is the shared server/Colab pixel transform; `type_dataset.py` validates frozen portable manifests and rejects test records from training. `type_bundle.py` creates explicitly separate development and sealed test archives. The [v4 protocol](../../../../docs/tech/document-type-v4.md) records independence checks and Colab prerequisites.

`type_release.py` verifies a frozen candidate and its source/operating-point evidence against an externally pinned freeze hash. It never changes serving or opens test data. The [MLOps runbook](../../../../docs/tech/document-classifier-mlops.md) covers backup, recovery, registration, cutover, monitoring and rollback.

`type_evaluation.py` guards frozen test manifests and computes document-level multiclass/quality metrics. `eval/l1/document_type_test.py` creates an immutable evaluation protocol and isolated nomination, measures the frozen test once, and opens its sealed result through the logged registry guard. [Independent r03 result](../../../../eval/results/doc1-r03-independent-test-2026-12-04.md).
