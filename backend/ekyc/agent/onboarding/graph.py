"""The onboarding graph: plan -> the checks in prerequisite waves -> plan -> finish.

The planner plans once when the case starts (every check, D-043) and again after successful
completion. The dispatcher runs the injected admission checks first, stopping on a non-pass,
then starts eligible checks in parallel prerequisite waves (LangGraph `Send`). It knows no
check by name: the service supplies the gates, order and prerequisites. Recovery is handled
by deterministic policy after the graph. State is checkpointed when the caller supplies a checkpointer
(`PostgresSaver`, the case id as the thread): a retried job resumes the wave it stopped in.
Policy runs after the graph, in `ekyc.service`, because this package may not import it
(import boundary S-13).
"""

from collections.abc import Callable, Mapping, Sequence, Set
from graphlib import TopologicalSorter
from typing import Annotated, Any, TypedDict

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from ekyc.agent.llm import LLMClient
from ekyc.agent.onboarding.planner import plan
from ekyc.contracts.check import CheckResult

# (check name, case id) -> CheckResult. Injected by the service layer: the agent reaches checks
# only through this registered callable; it does not receive the check inputs.
RunCheck = Callable[[str, str], CheckResult]


def merge_results(
    left: list[CheckResult], right: list[CheckResult]
) -> list[CheckResult]:
    """One result per check. An empty update is a new run on the same case (a retake, the
    same thread): it starts from nothing instead of adding to the previous run."""
    if not right:
        return []
    by_check = {r.check: r for r in left}
    by_check.update({r.check: r for r in right})
    return list(by_check.values())


class OnboardingState(TypedDict):
    case_id: str
    results: Annotated[list[CheckResult], merge_results]
    # The checks the planner started, in its order; empty once it said finish
    planned: list[str]


class CheckTask(TypedDict):
    case_id: str
    target: str


def build_onboarding_graph(
    *,
    check_order: Sequence[str],
    run_check: RunCheck,
    llm: LLMClient,
    prerequisites: Mapping[str, Set[str]] | None = None,
    admission_checks: Sequence[str] = (),
    checkpointer: BaseCheckpointSaver[str] | None = None,
) -> Any:
    needs = {name: set((prerequisites or {}).get(name, ())) for name in check_order}
    if not set().union(*needs.values()) <= set(check_order):
        raise ValueError("a prerequisite is not one of the checks")
    TopologicalSorter(needs).prepare()  # raises CycleError: a wave could never start

    def planner(state: OnboardingState) -> dict[str, Any]:
        completed = {r.check for r in state["results"]}
        actions = plan(completed, check_order, llm)
        return {"planned": [a.target for a in actions if a.action == "run_check"]}

    def dispatch(state: OnboardingState) -> list[Send] | str:
        if any(
            r.check in admission_checks and r.status != "pass" for r in state["results"]
        ):
            return END
        done = {r.check for r in state["results"]}
        todo = [name for name in state["planned"] if name not in done]
        if not todo:
            return (
                "planner"  # every planned check ran: the planning point after the join
            )
        return [
            Send("run_check", CheckTask(case_id=state["case_id"], target=name))
            for name in todo
            if needs[name] <= done
        ]

    def after_plan(state: OnboardingState) -> list[Send] | str:
        return dispatch(state) if state["planned"] else END

    def execute(state: CheckTask) -> dict[str, Any]:  # one check of a wave
        return {"results": [run_check(state["target"], state["case_id"])]}

    def join(state: OnboardingState) -> dict[str, Any]:
        del state  # runs once after each wave, when all of its checks have returned
        return {}

    # ty does not yet see a TypedDict as langgraph's StateLike (nor as a node's input
    # schema); mypy does.
    graph = StateGraph(OnboardingState)  # ty: ignore[invalid-argument-type]
    graph.add_node("planner", planner)
    graph.add_node("run_check", execute, input_schema=CheckTask)  # ty: ignore[no-matching-overload]
    graph.add_node("join", join)
    graph.add_edge(START, "planner")
    graph.add_conditional_edges("planner", after_plan, ["run_check", END])
    graph.add_edge("run_check", "join")
    graph.add_conditional_edges("join", dispatch, ["run_check", "planner", END])
    return graph.compile(checkpointer=checkpointer)
