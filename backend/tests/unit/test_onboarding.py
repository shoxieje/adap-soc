from collections.abc import Mapping
from datetime import date
from typing import Any, TypeVar

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel

from ekyc.agent.llm import DisabledLLM
from ekyc.agent.onboarding.checkpoint import onboarding_checkpoint_serializer
from ekyc.agent.onboarding.planner import fallback_plan, plan
from ekyc.contracts.check import CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.planner import PlannerAction
from ekyc.eval.batch import count_session_attempt, run_batch
from ekyc.service.onboarding import run_onboarding

T = TypeVar("T", bound=BaseModel)
ORDER = ["quality_gate", "ocr", "face_match"]
AS_OF = date(2026, 11, 18)


class ScriptedLLM(DisabledLLM):
    def __init__(self, actions: list[dict[str, str]]) -> None:
        self.answer = {"actions": actions}

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        return schema.model_validate(self.answer)


def run(target: str) -> dict[str, str]:
    return {
        "action": "run_check",
        "target": target,
        "user_message_key": "progress.checking",
    }


FINISH = {"action": "finish", "target": "policy", "user_message_key": "progress.done"}


def test_fallback_plans_every_remaining_check_then_finishes() -> None:
    assert [a.target for a in fallback_plan(set(), ORDER)] == ORDER
    assert [a.target for a in fallback_plan({"quality_gate"}, ORDER)] == ORDER[1:]
    assert fallback_plan(set(ORDER), ORDER) == [PlannerAction.model_validate(FINISH)]


def test_planner_cannot_finish_before_every_check_ran() -> None:
    llm = ScriptedLLM([FINISH])
    assert plan({"quality_gate"}, ORDER, llm) == fallback_plan({"quality_gate"}, ORDER)


def test_planner_cannot_skip_repeat_or_mix_in_finish() -> None:
    for actions in (
        [run("quality_gate"), run("ocr")],  # face_match skipped
        [run("quality_gate"), run("ocr"), run("ocr"), run("face_match")],
        [run("quality_gate"), run("ocr"), run("face_match"), FINISH],
        [],
    ):
        assert plan(set(), ORDER, ScriptedLLM(actions)) == fallback_plan(set(), ORDER)


def test_planner_output_outside_the_schema_falls_back() -> None:
    llm = ScriptedLLM(
        [{"action": "approve", "target": "case", "user_message_key": "k"}]
    )
    assert plan(set(), ORDER, llm) == fallback_plan(set(), ORDER)


def test_planner_may_choose_another_order() -> None:
    order = [run("face_match"), run("ocr"), run("quality_gate")]
    assert plan(set(), ORDER, ScriptedLLM(order)) == [
        PlannerAction.model_validate(a) for a in order
    ]


def test_walking_skeleton_stub_applicant_goes_to_review() -> None:
    d = run_onboarding("case-1", as_of=AS_OF, card_retakes=0)
    assert isinstance(d, Decision)
    assert (d.outcome, d.decided_by) == ("AMBER", "policy")
    assert d.flags == ["CHECK_ERROR", "CHECK_MISSING"]


def test_llm_on_and_off_give_the_same_outcome() -> None:
    """S-6 / ablation "LLM off": the policy outcome does not depend on the LLM."""

    class ReversedLLM(DisabledLLM):
        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            actions = [run(n) for n in reversed(data["remaining"])] or [FINISH]
            return schema.model_validate({"actions": actions})

    llm = ReversedLLM()
    assert run_onboarding(
        "case-1", as_of=AS_OF, card_retakes=0, llm=llm
    ) == run_onboarding("case-1", as_of=AS_OF, card_retakes=0)


def test_the_graph_state_is_kept_under_the_case_id() -> None:
    saver = InMemorySaver(serde=onboarding_checkpoint_serializer())  # as PostgresSaver
    run_onboarding("case-1", as_of=AS_OF, card_retakes=0, checkpointer=saver)
    state = saver.get_tuple({"configurable": {"thread_id": "case-1"}})
    assert state is not None
    assert {r.check for r in state.checkpoint["channel_values"]["results"]} == {
        "capture_quality"
    }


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
            "flags": ["CHECK_ERROR", "CHECK_MISSING"],
        }
    ]


def test_batch_attempt_history_counts_cases_not_retake_callbacks() -> None:
    history: dict[str, set[str]] = {}
    assert count_session_attempt(history, "synthetic-id", "case-1") == 1
    assert count_session_attempt(history, "synthetic-id", "case-1") == 1
    assert count_session_attempt(history, "synthetic-id", "case-2") == 2
