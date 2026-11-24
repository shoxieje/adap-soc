# checks/document: group A

**Owner:** M1.

#1 quality gate (OpenCV blur / glare / crop / card present), #2 OCR (PaddleOCR PP-OCRv3 DBNet +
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
