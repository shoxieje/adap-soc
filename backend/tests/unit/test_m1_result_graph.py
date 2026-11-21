from collections.abc import Mapping
from typing import Any

from ekyc.agent.llm import T
from ekyc.agent.onboarding.m1_graph import build_m1_result_graph
from ekyc.contracts.check import CheckResult


def test_m1_graph_invokes_the_explanation_tool_with_supplied_results() -> None:
    class ScriptedLLM:
        called = False

        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            self.called = True
            assert prompt_id == "m1_result_explanation/v1"
            assert data["result"] == "amber"
            return schema.model_validate({"reason": data["facts"][0]})

    check = CheckResult(
        check="face_match",
        score=0.2,
        direction="higher_is_safer",
        threshold=0.3,
        grey_zone=(0.1, 0.3),
        status="grey",
        reasons=[],
        evidence={},
        model_version="test",
        latency_ms=0,
    )
    llm = ScriptedLLM()
    graph = build_m1_result_graph(llm=llm)
    output = graph.invoke(
        {
            "case_id": "case-synthetic",
            "scores": [0.2],
            "result": "AMBER",
            "check_results": [check],
        }
    )

    assert llm.called
    assert set(output) == {"case_id", "result", "reason"}
    assert output["case_id"] == "case-synthetic"
    assert output["result"] == "AMBER"
    assert "ngưỡng 0.3" in output["reason"]
