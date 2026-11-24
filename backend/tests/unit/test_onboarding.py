from collections.abc import Mapping
from datetime import date
from typing import Any, TypeVar

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.planner import fallback_action, plan
from ekyc.contracts.check import CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.planner import PlannerAction
from ekyc.eval.batch import count_session_attempt, run_batch
from ekyc.service.onboarding import run_onboarding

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
    llm = ScriptedLLM(
        {"action": "finish", "target": "policy", "user_message_key": "progress.done"}
    )
    assert plan({"quality_gate"}, ORDER, llm) == fallback_action(
        {"quality_gate"}, ORDER
    )


def test_planner_output_outside_the_schema_falls_back() -> None:
    llm = ScriptedLLM({"action": "approve", "target": "case", "user_message_key": "k"})
    assert plan(set(), ORDER, llm) == fallback_action(set(), ORDER)


def test_planner_may_choose_another_allowed_check() -> None:
    llm = ScriptedLLM(
        {
            "action": "run_check",
            "target": "face_match",
            "user_message_key": "progress.checking",
        }
    )
    assert plan(set(), ORDER, llm) == PlannerAction(
        action="run_check", target="face_match", user_message_key="progress.checking"
    )


def test_walking_skeleton_stub_applicant_goes_to_review() -> None:
    d = run_onboarding("case-1", as_of=AS_OF, card_retakes=0)
    assert isinstance(d, Decision)
    assert (d.outcome, d.decided_by) == ("AMBER", "policy")
    assert d.flags == ["CHECK_ERROR"]


def test_llm_on_and_off_give_the_same_outcome() -> None:
    """S-6 / ablation "LLM off": the policy outcome does not depend on the LLM."""
    llm = ScriptedLLM(
        {
            "action": "run_check",
            "target": "deepfake",
            "user_message_key": "progress.checking",
        }
    )
    assert run_onboarding(
        "case-1", as_of=AS_OF, card_retakes=0, llm=llm
    ) == run_onboarding("case-1", as_of=AS_OF, card_retakes=0)


def test_the_graph_state_is_kept_under_the_case_id() -> None:
    saver = InMemorySaver()
    run_onboarding("case-1", as_of=AS_OF, card_retakes=0, checkpointer=saver)
    state = saver.get_tuple({"configurable": {"thread_id": "case-1"}})
    assert state is not None
    assert {r.check for r in state.checkpoint["channel_values"]["results"]} >= {"ocr"}


def test_the_checkpoint_serializer_restores_the_state_models() -> None:
    serializer = onboarding_checkpoint_serializer()
    values = [
        CheckResult(
            check="ocr",
            score=None,
            direction="higher_is_safer",
            threshold=None,
            grey_zone=None,
            status="error",
            reasons=["STUB"],
            evidence={},
            model_version="stub",
            latency_ms=0,
        ),
        PlannerAction(
            action="run_check", target="ocr", user_message_key="progress.checking"
        ),
    ]
    for value in values:
        assert serializer.loads_typed(serializer.dumps_typed(value)) == value


def test_the_batch_runner_reports_the_policy_outcome() -> None:
    rows = run_batch(["case-1"], as_of=AS_OF, run_case=run_onboarding)
    assert [r.model_dump() for r in rows] == [
        {
            "case_id": "case-1",
            "outcome": "AMBER",
            "decided_by": "policy",
            "flags": ["CHECK_ERROR"],
        }
    ]


def test_batch_attempt_history_counts_cases_not_retake_callbacks() -> None:
    history: dict[str, set[str]] = {}
    assert count_session_attempt(history, "synthetic-id", "case-1") == 1
    assert count_session_attempt(history, "synthetic-id", "case-1") == 1
    assert count_session_attempt(history, "synthetic-id", "case-2") == 2
