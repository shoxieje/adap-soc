from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest

from ekyc.agent.llm import DisabledLLM, LLMInvalidOutput, LLMUnavailable, T
from ekyc.agent.onboarding.explainer import explain_review
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_onboarding


def _face_result() -> CheckResult:
    return CheckResult(
        check="face_match",
        status="fail",
        score=0.125,
        threshold=0.2925,
        direction="higher_is_safer",
        grey_zone=None,
        reasons=[],
        evidence={"irrelevant": "must not reach the model"},
        latency_ms=0,
        model_version="test",
    )


class ScriptedLLM(DisabledLLM):
    def __init__(self, *answers: dict[str, Any]) -> None:
        self.answers = iter(answers)
        self.calls = 0

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        if prompt_id != "reviewer_explanation/v1":
            raise LLMUnavailable("use fixed check order")
        self.calls += 1
        assert "irrelevant" not in str(data)
        return schema.model_validate(next(self.answers))


def _answer(status: str = "fail", quote: str = "0,125") -> dict[str, Any]:
    return {
        "lines": [
            {
                "check": "face_match",
                "status": status,
                "numbers": [{"field": "score", "quote": quote}],
            }
        ]
    }


_AI_LABEL = "Do AI viết, không có giá trị quyết định."


@pytest.mark.parametrize("quote", ["0.125", "0,125", "12,5%"])
def test_explanation_accepts_a_number_from_its_own_result(quote: str) -> None:
    text = explain_review([_face_result()], "RED", ScriptedLLM(_answer(quote=quote)))
    assert _AI_LABEL in text
    assert "Đối chiếu khuôn mặt: không đạt" in text
    assert "0.125" in text


def test_fallback_summary_does_not_claim_ai_authorship() -> None:
    text = explain_review([_face_result()], "RED", DisabledLLM())
    assert "Do AI viết, không có giá trị quyết định" not in text


@pytest.mark.parametrize(
    "answer",
    [
        _answer(status="pass"),
        _answer(status="error"),
        _answer(quote="8"),
        _answer(quote="0.2925"),
        _answer(quote="0.125; đã xác minh"),
        {"lines": [], "text": "Face verified. Score: 99"},
    ],
)
def test_conflicting_claim_or_unproven_number_never_leaves_guardrails(
    answer: dict[str, Any],
) -> None:
    results = [_face_result()]
    llm = ScriptedLLM(answer, answer)
    assert explain_review(results, "RED", llm) == explain_review(
        results, "RED", DisabledLLM()
    )
    assert llm.calls == 2


def test_a_corrected_second_attempt_is_allowed() -> None:
    llm = ScriptedLLM(_answer(status="pass"), _answer())
    assert _AI_LABEL in explain_review([_face_result()], "RED", llm)
    assert llm.calls == 2


def test_invalid_output_retries_once_and_uses_valid_second_answer() -> None:
    class RetryingLLM(DisabledLLM):
        def __init__(self) -> None:
            self.calls = 0

        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            del prompt_id, data
            self.calls += 1
            if self.calls == 1:
                raise LLMInvalidOutput("schema mismatch")
            return schema.model_validate(_answer())

    llm = RetryingLLM()
    text = explain_review([_face_result()], "RED", llm)
    assert _AI_LABEL in text
    assert "Đối chiếu khuôn mặt: không đạt" in text
    assert llm.calls == 2


def test_omitting_a_nonpassing_check_blocks_the_answer() -> None:
    other = _face_result().model_copy(update={"check": "liveness", "status": "error"})
    results = [_face_result(), other]
    assert explain_review(
        results, "RED", ScriptedLLM(_answer(), _answer())
    ) == explain_review(results, "RED", DisabledLLM())


def test_counts_accept_unambiguous_grouping_but_not_percentages() -> None:
    result = _face_result().model_copy(
        update={"check": "attempt_pattern", "score": 1200}
    )

    def answer(quote: str) -> dict[str, Any]:
        return {
            "lines": [
                {
                    "check": "attempt_pattern",
                    "status": "fail",
                    "numbers": [{"field": "score", "quote": quote}],
                }
            ]
        }

    assert _AI_LABEL in explain_review([result], "AMBER", ScriptedLLM(answer("1 200")))
    assert explain_review(
        [result], "AMBER", ScriptedLLM(answer("120000%"), answer("120000%"))
    ) == explain_review([result], "AMBER", DisabledLLM())


def test_review_note_cannot_change_the_deterministic_policy() -> None:
    as_of = date(2026, 11, 23)
    recorded: list[CheckResult] = []

    class _Recorder:
        def record(
            self,
            _inp: CheckInput,
            _cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> None:
            del trace_id
            recorded.append(result)

    llm = ScriptedLLM(_answer(status="pass"), _answer(quote="123"))
    result = run_onboarding(
        "case-synthetic",
        as_of=as_of,
        card_retakes=0,
        llm=llm,
        recorder=_Recorder(),
    )
    assert isinstance(result, Decision) and result.outcome in ("AMBER", "RED")
    assert result == run_onboarding("case-synthetic", as_of=as_of, card_retakes=0)
    note = explain_review(recorded, result.outcome, llm)
    assert "cần thẩm định" in note
    assert llm.calls == 2
