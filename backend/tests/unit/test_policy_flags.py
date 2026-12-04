"""Reason flags: why a case is AMBER or RED, set by policy from the check that fired the rule."""

from typing import get_args

import pytest
from pydantic import ValidationError

from ekyc.contracts.check import CheckResult, CheckStatus
from ekyc.contracts.decision import _FLAG_LABELS, Decision, Flag
from ekyc.policy.engine import evaluate
from ekyc.policy.thresholds import load_thresholds

THRESHOLDS = load_thresholds()


def result(
    check: str, status: CheckStatus, *, reasons: list[str] | None = None
) -> CheckResult:
    cfg = THRESHOLDS.checks[check]
    return CheckResult(
        check=check,
        score=None,
        direction=cfg.direction,
        threshold=cfg.threshold,
        grey_zone=cfg.grey_zone,
        status=status,
        reasons=list(reasons or []),
        evidence={},
        model_version="test",
        latency_ms=0,
    )


def decide(**statuses: CheckStatus) -> Decision:
    results = {c: result(c, "pass") for c in THRESHOLDS.required_checks}
    for check, status in statuses.items():
        results[check] = result(check, status)
    d = evaluate(
        "case",
        list(results.values()),
        THRESHOLDS,
        card_retakes=THRESHOLDS.retry_budgets.quality_per_step,
    )
    assert isinstance(d, Decision)
    return d


def test_all_pass_is_green_with_no_flags() -> None:
    d = decide()
    assert (d.outcome, d.flags) == ("GREEN", [])
    assert d.label == "Tất cả kiểm tra đều đạt"


def test_amber_label_says_the_document_image_is_blurred() -> None:
    results = {c: result(c, "pass") for c in THRESHOLDS.required_checks}
    results["quality_gate"] = result("quality_gate", "fail", reasons=["CARD_BLURRED"])

    d = evaluate(
        "case",
        list(results.values()),
        THRESHOLDS,
        card_retakes=THRESHOLDS.retry_budgets.quality_per_step,
    )

    assert isinstance(d, Decision)
    assert (d.outcome, d.label) == ("AMBER", "Ảnh giấy tờ bị mờ")
    assert d.model_dump(mode="json")["label"] == "Ảnh giấy tờ bị mờ"


def test_the_first_final_colour_hit_names_the_label_not_a_later_blur() -> None:
    results = {c: result(c, "pass") for c in THRESHOLDS.required_checks}
    results["face_match"] = result("face_match", "grey")
    results["quality_gate"] = result("quality_gate", "fail", reasons=["CARD_BLURRED"])

    d = evaluate(
        "case",
        list(results.values()),
        THRESHOLDS,
        card_retakes=THRESHOLDS.retry_budgets.quality_per_step,
    )

    assert isinstance(d, Decision)
    assert d.flags[0] == "FACE_MISMATCH"
    assert d.label == "Khuôn mặt không khớp hoặc chưa đủ tin cậy"


def test_a_decision_reads_back_from_its_own_json() -> None:
    d = decide(forgery="hard_fail")
    assert Decision.model_validate(d.model_dump(mode="json")) == d
    assert Decision.model_validate_json(d.model_dump_json()) == d


def test_every_flag_has_a_label() -> None:
    assert set(_FLAG_LABELS) == set(get_args(Flag))


def test_a_reviewer_decision_is_labelled_by_its_reason_code() -> None:
    d = Decision(
        case_id="case",
        outcome="GREEN",
        decided_by="reviewer",
        rule_trace=[],
        policy_version="v",
        reviewer_id="reviewer-1",
        reason_code="documents_verified",
        action="approve",
    )
    assert d.label == "Documents verified"


def test_blacklist_hit_is_red_and_flagged_blacklisted() -> None:
    d = decide(blacklist="hard_fail")
    assert (d.outcome, d.flags) == ("RED", ["BLACKLISTED"])


def test_duplicate_face_is_red_and_flagged() -> None:
    d = decide(duplicate_face="hard_fail")
    assert (d.outcome, d.flags) == ("RED", ["DUPLICATE_IDENTITY"])


def test_deepfake_is_amber_and_flagged() -> None:
    d = decide(deepfake="fail")
    assert (d.outcome, d.flags) == ("AMBER", ["DEEPFAKE_SUSPECTED"])


def test_grey_face_match_is_amber_and_flagged_face_mismatch() -> None:
    d = decide(face_match="grey")
    assert (d.outcome, d.flags) == ("AMBER", ["FACE_MISMATCH"])


def test_red_flags_come_before_amber_flags() -> None:
    d = decide(attempt_pattern="fail", forgery="hard_fail")
    assert (d.outcome, d.flags) == ("RED", ["FORGED_DOCUMENT", "SUSPICIOUS_ATTEMPTS"])
    assert d.label == "Nghi ngờ giấy tờ giả hoặc chụp lại"


def test_a_check_error_is_flagged_check_error() -> None:
    d = decide(liveness="error")
    assert (d.outcome, d.flags) == ("AMBER", ["CHECK_ERROR"])


def test_a_missing_required_check_is_flagged_check_missing() -> None:
    results = [result(c, "pass") for c in THRESHOLDS.required_checks if c != "liveness"]
    d = evaluate("case", results, THRESHOLDS, card_retakes=0)
    assert isinstance(d, Decision)
    assert (d.outcome, d.flags) == ("AMBER", ["CHECK_MISSING"])


def test_r1b_with_another_red_keeps_the_id_rule_reason() -> None:
    d = decide(cccd_rules="fail", ocr="grey", blacklist="hard_fail")
    assert d.outcome == "RED"
    assert d.flags == ["BLACKLISTED", "ID_RULE_VIOLATION", "OCR_UNCERTAIN"]
    assert "cccd_rules" in {k for h in d.rule_trace for k in h.inputs}


def test_a_check_outside_onboarding_is_rejected() -> None:
    results = [result(c, "pass") for c in THRESHOLDS.required_checks]
    results.append(result("aml", "hard_fail"))
    with pytest.raises(ValueError):
        evaluate("case", results, THRESHOLDS, card_retakes=0)


def test_a_policy_decision_must_flag_exactly_its_non_green_outcomes() -> None:
    with pytest.raises(ValidationError):
        Decision(
            case_id="c",
            outcome="GREEN",
            decided_by="policy",
            rule_trace=[],
            flags=["BLACKLISTED"],
            policy_version="v",
        )
    with pytest.raises(ValidationError):
        Decision(
            case_id="c",
            outcome="AMBER",
            decided_by="policy",
            rule_trace=[],
            flags=[],
            policy_version="v",
        )
