"""Explicit admission fixtures for tests whose subject is downstream identity checks."""

import pytest

from ekyc.checks.base import check_result
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service import onboarding
from ekyc.timing import Timer


@pytest.fixture
def admitted_documents(monkeypatch: pytest.MonkeyPatch) -> None:
    class AdmissionPass:
        def __init__(self, name: str, number: int) -> None:
            self.name, self.number = name, number

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            _ = inp
            return check_result(
                self.name,
                cfg,
                Timer(),
                status="pass",
                score=1.0,
                reasons=[],
                evidence={},
                model_version="synthetic-admission",
            )

    checks = dict(ONBOARDING_CHECKS)
    for name in ("capture_quality", "document_type", "quality_gate"):
        checks[name] = AdmissionPass(name, checks[name].number)
    monkeypatch.setattr(onboarding, "ONBOARDING_CHECKS", checks)
