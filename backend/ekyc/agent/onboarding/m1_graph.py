"""Run the M1 explanation tool on check results supplied by the backend."""

from typing import NotRequired, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from ekyc.agent.llm import LLMClient
from ekyc.agent.tools import M1ResultOutput, output_m1_result
from ekyc.contracts.check import CheckResult


class M1GraphInput(TypedDict):
    case_id: str
    scores: list[float]
    result: str
    check_results: list[CheckResult]


class _M1State(M1GraphInput):
    reason: NotRequired[str]


def build_m1_result_graph(
    *, llm: LLMClient
) -> CompiledStateGraph[_M1State, None, M1GraphInput, M1ResultOutput]:  # ty: ignore[invalid-type-arguments]
    """Run output_m1_result with the supplied M1 batch and the injected LLM."""

    def explain(state: _M1State) -> M1ResultOutput:
        return output_m1_result(
            state["case_id"],
            state["scores"],
            state["result"],
            check_results=state["check_results"],
            llm=llm,
        )

    # ty does not yet see a TypedDict as LangGraph's StateLike.
    graph = StateGraph(
        _M1State,  # ty: ignore[invalid-argument-type]
        input_schema=M1GraphInput,  # ty: ignore[invalid-argument-type]
        output_schema=M1ResultOutput,  # ty: ignore[invalid-argument-type]
    )
    graph.add_node("output_m1_result", explain)
    graph.add_edge(START, "output_m1_result")
    graph.add_edge("output_m1_result", END)
    return graph.compile()
