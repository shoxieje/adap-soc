from collections.abc import Mapping
from typing import Any

import pytest

from ekyc.agent.llm import DisabledLLM, T
from ekyc.agent.tools import output_m1_result
from ekyc.contracts.check import CheckResult


def _face_check() -> CheckResult:
    return CheckResult(
        check="face_match",
        score=0.2,
        direction="higher_is_safer",
        threshold=0.3,
        grey_zone=(0.1, 0.3),
        status="grey",
        reasons=["TEST_ONLY"],
        evidence={"private_field": "do-not-send"},
        model_version="test",
        latency_ms=0,
    )


def test_m1_explanation_preserves_input_result_and_excludes_identifiers() -> None:
    class ScriptedLLM:
        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            assert prompt_id == "m1_result_explanation/v1"
            assert data["result"] == "amber"
            assert "case-synthetic" not in str(data)
            assert "do-not-send" not in str(data)
            return schema.model_validate({"reason": data["facts"][0]})

    output = output_m1_result(
        "case-synthetic",
        [0.2],
        "AMBER",
        check_results=[_face_check()],
        llm=ScriptedLLM(),
    )
    assert output["case_id"] == "case-synthetic"
    assert output["result"] == "AMBER"
    assert "ngưỡng 0.3" in output["reason"]


def test_m1_explanation_falls_back_when_model_is_unavailable() -> None:
    output = output_m1_result(
        "case-synthetic",
        [0.2],
        "AMBER",
        check_results=[_face_check()],
        llm=DisabledLLM(),
    )
    assert output["result"] == "AMBER"
    assert "điểm 0.2" in output["reason"]


def test_m1_explanation_rejects_unsupported_claim_and_explains_scoreless_check() -> (
    None
):
    class ScriptedLLM:
        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            assert prompt_id == "m1_result_explanation/v1"
            assert data["result"] == "red"
            return schema.model_validate({"reason": "Đã xác minh danh tính."})

    check = _face_check().model_copy(
        update={
            "check": "cccd_rules",
            "score": None,
            "threshold": None,
            "grey_zone": None,
            "status": "hard_fail",
        }
    )
    output = output_m1_result(
        "case-synthetic", [], "RED", check_results=[check], llm=ScriptedLLM()
    )
    assert output["reason"] == "Đối chiếu quy tắc CCCD: không đạt điều kiện bắt buộc."


def test_m1_explanation_rejects_scores_that_do_not_match_checks() -> None:
    with pytest.raises(ValueError, match="scores must match"):
        output_m1_result(
            "case-synthetic",
            [0.9],
            "AMBER",
            check_results=[_face_check()],
            llm=DisabledLLM(),
        )
