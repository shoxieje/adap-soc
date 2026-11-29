"""The planner: plans the checks at each planning point. It chooses only among allowed edges
(architecture §3)."""

from collections.abc import Collection, Sequence

from pydantic import ValidationError

from ekyc.agent.llm import LLMClient, LLMUnavailable
from ekyc.contracts.planner import PlannerAction, PlannerPlan
from ekyc.observe import observe

PLANNER_PROMPT_ID = "planner_system/v1"


def fallback_plan(
    completed: Collection[str], order: Sequence[str]
) -> list[PlannerAction]:
    """The fixed set (baseline B3): every check not yet run, in the default order, or `finish`
    once all have run. Used whenever the LLM is off or proposes a plan outside the edges."""
    remaining = [name for name in order if name not in completed]
    if remaining:
        return [
            PlannerAction(
                action="run_check", target=name, user_message_key="progress.checking"
            )
            for name in remaining
        ]
    return [
        PlannerAction(
            action="finish", target="policy", user_message_key="progress.done"
        )
    ]


def _allowed(
    actions: Sequence[PlannerAction], completed: Collection[str], order: Sequence[str]
) -> bool:
    remaining = [name for name in order if name not in completed]
    if not remaining:  # the only edge is finish
        return list(actions) == fallback_plan(completed, order)
    # Every remaining check, once: the planner orders them but cannot skip one (that would
    # be CHECK_MISSING), finish early, or ask for a step the graph does not have yet
    # (request_retake / request_document land with their edges).
    return sorted(a.target for a in actions) == sorted(remaining) and all(
        a.action == "run_check" and a.user_message_key == "progress.checking"
        for a in actions
    )


def plan(
    completed: Collection[str], order: Sequence[str], llm: LLMClient
) -> list[PlannerAction]:
    """The LLM's plan when it is an allowed edge, else the fixed set. Logged as `planner.step`
    with the outcome: `llm`, `fallback` (no usable answer) or `blocked` (an answer outside
    the allowed edges: the guardrail block rate, eval-plan §4)."""
    with observe("planner.step") as o:
        try:
            answer = llm.structured(
                prompt_id=PLANNER_PROMPT_ID,
                data={
                    "completed": sorted(completed),
                    "remaining": [n for n in order if n not in completed],
                },
                schema=PlannerPlan,
            )
        except LLMUnavailable, ValidationError:
            o.note(outcome="fallback")
            return fallback_plan(completed, order)
        if not _allowed(answer.actions, completed, order):
            o.note(outcome="blocked", proposed=[a.action for a in answer.actions])
            return fallback_plan(completed, order)
        o.note(outcome="llm")
        return list(answer.actions)
