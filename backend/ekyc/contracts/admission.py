"""Capture feedback contains only usability and document support, never fraud results."""

from typing import Literal

from pydantic import BaseModel, ConfigDict

from ekyc.contracts.check import CheckResult


class CardAdmission(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    action: Literal[
        "ready", "retake", "unsupported", "uncertain", "unavailable", "review"
    ]
    code: str
    quality: CheckResult
    document: CheckResult | None
