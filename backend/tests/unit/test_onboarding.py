from collections.abc import Mapping
from datetime import date
from typing import Any, TypeVar

from pydantic import BaseModel

from ekyc.agent.onboarding.planner import fallback_action, plan
from ekyc.contracts.decision import Decision
from ekyc.contracts.planner import PlannerAction
from ekyc.service import run_onboarding

T = TypeVar("T", bound=BaseModel)
ORDER = ["quality_gate", "ocr", "face_match"]
AS_OF = date(2026, 11, 18)


class ScriptedLLM:
    def __init__(self, answer: dict[str, str]) -> None:
        self.answer = answer

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        return schema.model_validate(self.answer)


def test_fallback_runs_checks_in_order_then_finishes() -> None:
    assert fallback_action(set(), ORDER).target == "quality_gate"
    assert fallback_action({"quality_gate"}, ORDER).target == "ocr"
    assert fallback_action(set(ORDER), ORDER).action == "finish"


def test_planner_cannot_finish_before_every_check_ran() -> None:
    llm = ScriptedLLM({"action": "finish", "target": "policy", "user_message_key": "k"})
    assert plan({"quality_gate"}, ORDER, llm) == fallback_action(
        {"quality_gate"}, ORDER
    )


def test_planner_output_outside_the_schema_falls_back() -> None:
    llm = ScriptedLLM({"action": "approve", "target": "case", "user_message_key": "k"})
    assert plan(set(), ORDER, llm) == fallback_action(set(), ORDER)


def test_planner_may_choose_another_allowed_check() -> None:
    llm = ScriptedLLM(
        {"action": "run_check", "target": "face_match", "user_message_key": "k"}
    )
    assert plan(set(), ORDER, llm) == PlannerAction(
        action="run_check", target="face_match", user_message_key="k"
    )


def test_walking_skeleton_stub_applicant_goes_to_review() -> None:
    d = run_onboarding("case-1", as_of=AS_OF, card_retakes=0)
    assert isinstance(d, Decision)
    assert (d.outcome, d.decided_by) == ("AMBER", "policy")
    assert d.flags == ["CHECK_ERROR"]


def test_llm_on_and_off_give_the_same_outcome() -> None:
    """S-6 / ablation "LLM off": the policy outcome does not depend on the LLM."""
    llm = ScriptedLLM(
        {"action": "run_check", "target": "deepfake", "user_message_key": "k"}
    )
    assert run_onboarding(
        "case-1", as_of=AS_OF, card_retakes=0, llm=llm
    ) == run_onboarding("case-1", as_of=AS_OF, card_retakes=0)
