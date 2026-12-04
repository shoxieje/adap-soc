"""Checks A: document. #1 quality gate, #2 OCR, #3 CCCD rules, #4 forgery / recapture."""

from ekyc.checks.document.capture_quality import CaptureQuality
from ekyc.checks.document.document_type import DocumentType
from ekyc.checks.document.forgery import Forgery
from ekyc.checks.document.ocr import OCRCheck
from ekyc.checks.document.quality import QualityGate
from ekyc.checks.document.rules import CCCDRules

QUALITY_GATE = QualityGate()
CAPTURE_QUALITY = CaptureQuality()
DOCUMENT_TYPE = DocumentType()
OCR = OCRCheck()
CCCD_RULES = CCCDRules()
FORGERY = Forgery()
