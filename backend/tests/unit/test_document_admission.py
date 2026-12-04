"""Admission is enforced through the same service used by API and batch jobs."""

from datetime import date

import pytest

from ekyc.checks.base import Check, check_result
from ekyc.checks.registry import ONBOARDING_CHECKS
from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.policy.engine import DocumentRequest
from ekyc.policy.thresholds import load_thresholds
from ekyc.service import onboarding
from ekyc.timing import Timer


def test_unusable_capture_stops_before_ocr_forgery_and_biometrics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    class RecordedCheck:
        number = 1

        def __init__(self, name: str) -> None:
            self.name = name

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            _ = inp
            calls.append(self.name)
            status: CheckStatus = "fail" if self.name == "capture_quality" else "pass"
            return check_result(
                self.name,
                cfg,
                Timer(),
                status=status,
                score=0.0,
                reasons=["CARD_BLURRED"] if status == "fail" else [],
                evidence={},
                model_version="test",
            )

    checks: dict[str, Check] = {name: RecordedCheck(name) for name in ONBOARDING_CHECKS}
    monkeypatch.setattr(onboarding, "ONBOARDING_CHECKS", checks)
    result = onboarding.run_onboarding(
        "case-blurred",
        as_of=date(2026, 12, 3),
        card_retakes=0,
    )
    assert calls == ["capture_quality"]
    assert isinstance(result, DocumentRequest)
    assert result.retake_hint == "blur"
    assert all(hit.flag != "RETRY_EXHAUSTED" for hit in result.rule_trace)


def test_document_classifier_distinguishes_wrong_side_unsupported_and_uncertain(
    tmp_path: object,
) -> None:
    from ekyc.checks.document.document_type import classify_document

    cfg = CheckThreshold(direction="higher_is_safer", threshold=0.9)
    _ = tmp_path
    assert classify_document([0.96, 0.02, 0.02], "front", cfg) == (
        "pass",
        "DOCUMENT_SUPPORTED",
    )
    assert classify_document([0.02, 0.96, 0.02], "front", cfg) == (
        "fail",
        "WRONG_DOCUMENT_SIDE",
    )
    assert classify_document([0.02, 0.02, 0.96], "front", cfg) == (
        "fail",
        "DOCUMENT_UNSUPPORTED",
    )
    assert classify_document([0.36, 0.34, 0.30], "front", cfg) == (
        "grey",
        "DOCUMENT_UNCERTAIN",
    )
    assert classify_document([float("nan"), 0.0, 1.0], "front", cfg) == (
        "error",
        "MODEL_OUTPUT_INVALID",
    )


def test_unsupported_document_requests_replacement_without_a_fraud_verdict() -> None:
    from ekyc.policy.engine import DocumentRequest, evaluate
    from ekyc.policy.thresholds import load_thresholds

    th = load_thresholds()
    cfg = CheckThreshold(direction="higher_is_safer", threshold=0.9)
    document = check_result(
        "document_type",
        cfg,
        Timer(),
        status="fail",
        score=0.99,
        reasons=["DOCUMENT_UNSUPPORTED"],
        evidence={},
        model_version="test",
    )
    result = evaluate("case-other", [document], th, card_retakes=0)
    assert isinstance(result, DocumentRequest)
    assert result.kind == "unsupported"


def test_clear_unsupported_document_stops_before_supported_card_quality(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    class Gate:
        number = 14

        def __init__(self, name: str) -> None:
            self.name = name

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            calls.append(self.name)
            return check_result(
                self.name,
                cfg,
                Timer(),
                status="fail"
                if self.name in {"document_type", "quality_gate"}
                else "pass",
                score=0.99,
                reasons=["DOCUMENT_UNSUPPORTED"]
                if self.name == "document_type"
                else ["GLARE_DETECTED"]
                if self.name == "quality_gate"
                else [],
                evidence={},
                model_version="test",
            )

    monkeypatch.setattr(
        onboarding,
        "ONBOARDING_CHECKS",
        {name: Gate(name) for name in ONBOARDING_CHECKS},
    )
    result = onboarding.run_onboarding(
        "case-clear-unsupported", as_of=date(2026, 12, 4), card_retakes=0
    )
    assert calls == ["capture_quality", "document_type"]
    assert isinstance(result, DocumentRequest) and result.kind == "unsupported"


@pytest.mark.parametrize(
    ("status", "reason", "kind"),
    [
        ("fail", "DOCUMENT_UNSUPPORTED", "unsupported"),
        ("fail", "WRONG_DOCUMENT_SIDE", "retake"),
        ("grey", "DOCUMENT_UNCERTAIN", "uncertain"),
        ("error", "MODEL_MISSING", None),
    ],
)
def test_document_admission_blocks_all_downstream_checks(
    monkeypatch: pytest.MonkeyPatch,
    status: CheckStatus,
    reason: str,
    kind: str | None,
) -> None:
    calls: list[str] = []

    class Gate:
        number = 13

        def __init__(self, name: str) -> None:
            self.name = name

        def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
            _ = inp
            calls.append(self.name)
            return check_result(
                self.name,
                cfg,
                Timer(),
                status=status if self.name == "document_type" else "pass",
                score=0.95,
                reasons=[reason] if self.name == "document_type" else [],
                evidence={},
                model_version="test",
            )

    monkeypatch.setattr(
        onboarding,
        "ONBOARDING_CHECKS",
        {name: Gate(name) for name in ONBOARDING_CHECKS},
    )
    result = onboarding.run_onboarding(
        "case-document", as_of=date(2026, 12, 3), card_retakes=0
    )
    assert calls == ["capture_quality", "document_type"]
    if kind is None:
        assert isinstance(result, Decision) and result.outcome == "AMBER"
        assert "CHECK_ERROR" in result.flags
    else:
        assert isinstance(result, DocumentRequest) and result.kind == kind


def test_uncertainty_exhaustion_and_explicit_review_never_activate() -> None:
    from ekyc.policy.engine import evaluate

    th = load_thresholds()
    r = check_result(
        "document_type",
        th.checks["document_type"],
        Timer(),
        status="grey",
        score=0.5,
        reasons=["DOCUMENT_UNCERTAIN"],
        evidence={},
        model_version="test",
    )
    for count, requested in [(th.retry_budgets.quality_per_step, False), (0, True)]:
        result = evaluate(
            "case", [r], th, card_retakes=count, review_requested=requested
        )
        assert isinstance(result, Decision) and result.outcome == "AMBER"
        assert "DOCUMENT_UNCERTAIN" in result.flags
        assert "FORGED_DOCUMENT" not in result.flags


def test_review_request_cannot_hide_a_hard_failure() -> None:
    from ekyc.policy.engine import evaluate

    th = load_thresholds()
    r = check_result(
        "forgery",
        th.checks["forgery"],
        Timer(),
        status="hard_fail",
        score=1.0,
        reasons=["FORGED_DOCUMENT"],
        evidence={},
        model_version="test",
    )
    result = evaluate("case", [r], th, card_retakes=0, review_requested=True)
    assert isinstance(result, Decision) and result.outcome == "RED"
