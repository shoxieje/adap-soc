"""The planner: picks the next step. It chooses only among allowed edges (architecture §3)."""

from collections.abc import Collection, Sequence

from pydantic import ValidationError

from ekyc.agent.llm import LLMClient, LLMUnavailable
from ekyc.contracts.planner import PlannerAction
from ekyc.observe import observe

PLANNER_PROMPT_ID = "planner_system/v1"


def fallback_action(completed: Collection[str], order: Sequence[str]) -> PlannerAction:
    """The fixed default order (baseline B3). Used whenever the LLM is off or proposes a bad step."""
    for name in order:
        if name not in completed:
            return PlannerAction(
                action="run_check", target=name, user_message_key="progress.checking"
            )
    return PlannerAction(
        action="finish", target="policy", user_message_key="progress.done"
    )


def _allowed(
    action: PlannerAction, completed: Collection[str], order: Sequence[str]
) -> bool:
    if action.action == "run_check":
        return (
            action.target in order
            and action.target not in completed
            and action.user_message_key == "progress.checking"
        )
    if action.action == "finish":
        # the planner cannot skip a check
        return (
            action.target == "policy"
            and action.user_message_key == "progress.done"
            and all(name in completed for name in order)
        )
    # request_retake / request_document land with the quality gate (W2): until the graph has
    # those edges, they fall back.
    return False


def plan(
    completed: Collection[str], order: Sequence[str], llm: LLMClient
) -> PlannerAction:
    """The LLM's proposal when it is an allowed edge, else the fixed order. Logged as
    `planner.step` with the outcome: `llm`, `fallback` (no usable answer) or `blocked` (an
    answer outside the allowed edges: the guardrail block rate, eval-plan §4)."""
    with observe("planner.step") as o:
        try:
            action = llm.structured(
                prompt_id=PLANNER_PROMPT_ID,
                data={
                    "completed": sorted(completed),
                    "remaining": [n for n in order if n not in completed],
                },
                schema=PlannerAction,
            )
        except LLMUnavailable, ValidationError:
            o.note(outcome="fallback")
            return fallback_action(completed, order)
        if not _allowed(action, completed, order):
            o.note(outcome="blocked", proposed=action.action)
            return fallback_action(completed, order)
        o.note(outcome="llm")
        return action
