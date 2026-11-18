"""Checks A: document. #1 quality gate, #2 OCR, #3 CCCD rules, #4 forgery / recapture."""

from ekyc.checks.base import StubCheck
from ekyc.checks.document.rules import CCCDRules

QUALITY_GATE = StubCheck(name="quality_gate", number=1)
OCR = StubCheck(name="ocr", number=2)
CCCD_RULES = CCCDRules()
FORGERY = StubCheck(name="forgery", number=4)
