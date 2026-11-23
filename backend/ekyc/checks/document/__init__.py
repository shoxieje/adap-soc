"""Checks A: document. #1 quality gate, #2 OCR, #3 CCCD rules, #4 forgery / recapture."""

from ekyc.checks.base import StubCheck
from ekyc.checks.document.rules import CCCDRules
from ekyc.checks.document.quality import QualityGate
from ekyc.checks.document.ocr import OCRCheck
from ekyc.checks.document.forgery import Forgery


QUALITY_GATE = QualityGate()
OCR = OCRCheck()
CCCD_RULES = CCCDRules()
FORGERY = Forgery()
