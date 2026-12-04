"""Upload-time admission. The onboarding service independently enforces both gates."""

from typing import Literal

from ekyc.checks.document.capture_quality import CaptureQuality
from ekyc.checks.document.document_type import DocumentType
from ekyc.checks.document.quality import QualityGate
from ekyc.contracts.admission import CardAdmission
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import Thresholds
from ekyc.service.onboarding import run_check
from ekyc.storage.store import ImageStore


def assess_card(
    card: CardCapture, store: ImageStore, thresholds: Thresholds
) -> CardAdmission:
    inp = CheckInput(
        subject_id=card.capture_id,
        as_of=card.captured_at.date(),
        refs={f"card_{card.side}": card.capture_id},
    )
    quality = run_check(
        CaptureQuality(store=lambda: store),
        inp,
        thresholds.checks["capture_quality"],
        recorder=None,
    )
    if quality.status != "pass":
        return CardAdmission(
            action="unavailable" if quality.status == "error" else "retake",
            code=quality.reasons[0] if quality.reasons else "CAPTURE_UNREADABLE",
            quality=quality,
            document=None,
        )
    document = run_check(
        DocumentType(store=lambda: store),
        inp,
        thresholds.checks["document_type"],
        recorder=None,
    )
    action: Literal[
        "ready", "retake", "unsupported", "uncertain", "unavailable", "review"
    ] = (
        "ready"
        if document.status == "pass"
        else "unavailable"
        if document.status == "error"
        else "uncertain"
        if document.status == "grey"
        else "unsupported"
        if "DOCUMENT_UNSUPPORTED" in document.reasons
        else "retake"
    )
    if action == "ready":
        quality = run_check(
            QualityGate(store=lambda: store),
            inp,
            thresholds.checks["quality_gate"],
            recorder=None,
        )
        if quality.status != "pass":
            action = "unavailable" if quality.status == "error" else "retake"
            return CardAdmission(
                action=action,
                code=quality.reasons[0] if quality.reasons else "CAPTURE_UNREADABLE",
                quality=quality,
                document=document,
            )
    return CardAdmission(
        action=action,
        code=document.reasons[0] if document.reasons else "DOCUMENT_SUPPORTED",
        quality=quality,
        document=document,
    )
