"""Placeholder onboarding graph: planner -> run_check -> planner ... -> finish.

PLACEHOLDER (W1, Lead): upload, retake and consent nodes and the explainer come next. The
graph state is checkpointed per case when the caller hands in a checkpointer (case memory:
`PostgresSaver` in the app and the batch runner, the case id as the thread). Policy runs after the graph, in `ekyc.service`, because
this package may not import it (import boundary S-13).
"""

from collections.abc import Callable, Mapping, Sequence, Set
from typing import Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph

from ekyc.agent.llm import LLMClient
from ekyc.agent.onboarding.planner import plan
from ekyc.contracts.check import CheckResult
from ekyc.contracts.planner import PlannerAction

# (check name, case id) -> CheckResult. Injected by the service layer: the agent reaches checks
# only through this registered callable; it does not receive the check inputs.
RunCheck = Callable[[str, str], CheckResult]


class OnboardingState(TypedDict):
    case_id: str
    results: list[CheckResult]
    next_action: PlannerAction | None


def build_onboarding_graph(
    *,
    check_order: Sequence[str],
    run_check: RunCheck,
    llm: LLMClient,
    prerequisites: Mapping[str, Set[str]] | None = None,
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> Any:
    def planner(state: OnboardingState) -> dict[str, Any]:
        completed = {r.check for r in state["results"]}
        available = [
            name
            for name in check_order
            if completed.issuperset((prerequisites or {}).get(name, ()))
        ]
        return {"next_action": plan(completed, available, llm)}

    def execute(state: OnboardingState) -> dict[str, Any]:
        action = state["next_action"]
        assert action is not None and action.action == "run_check"
        return {
            "results": [*state["results"], run_check(action.target, state["case_id"])]
        }

    def route(state: OnboardingState) -> str:
        action = state["next_action"]
        return (
            "run_check" if action is not None and action.action == "run_check" else END
        )

    # ty does not yet see a TypedDict as langgraph's StateLike; mypy does.
    graph = StateGraph(OnboardingState)  # ty: ignore[invalid-argument-type]
    graph.add_node("planner", planner)
    graph.add_node("run_check", execute)
    graph.add_edge(START, "planner")
    graph.add_conditional_edges("planner", route, ["run_check", END])
    graph.add_edge("run_check", "planner")
    return graph.compile(checkpointer=checkpointer)
