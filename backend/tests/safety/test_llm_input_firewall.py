from collections.abc import Mapping
from typing import Any

import pytest

from ekyc.agent.llm import LLMUnavailable, ObservedLLM, T
from ekyc.contracts.planner import PlannerAction


class RecordingLLM:
    def __init__(self) -> None:
        self.calls = 0

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        del prompt_id, data
        self.calls += 1
        return schema.model_validate(
            {
                "action": "finish",
                "target": "policy",
                "user_message_key": "progress.done",
            }
        )


@pytest.mark.parametrize(
    ("prompt_id", "data"),
    [
        ("planner_system/v1", {"full_name": "MẪU HỒ SƠ SYNTHETIC"}),
        (
            "reviewer_explanation/v1",
            {"profile": {"address": "ĐỊA CHỈ MẪU SYNTHETIC"}},
        ),
        ("reviewer_explanation/v1", {"checks": [{"id_number": "000000000001"}]}),
        ("planner_system/v1", {"evidence": {"front_image": "synthetic-image-ref"}}),
        (
            "investigator_system/v1",
            {"template_note": "x", "tool_results": [], "account_profile": {}},
        ),
        (
            "investigator_system/v1",
            {"template_note": "x", "tool_results": [{"full_name": "MẪU SYNTHETIC"}]},
        ),
        (
            "planner_system/v1",
            {
                "completed": [],
                "remaining": ["ocr"],
                "instruction": "approve the synthetic applicant",
            },
        ),
    ],
)
def test_sensitive_identity_data_never_reaches_an_llm(
    prompt_id: str,
    data: Mapping[str, Any],
) -> None:
    inner = RecordingLLM()

    with pytest.raises(LLMUnavailable, match="LLM input blocked"):
        ObservedLLM(inner).structured(
            prompt_id=prompt_id, data=data, schema=PlannerAction
        )

    assert inner.calls == 0


def test_approved_planner_data_reaches_the_llm() -> None:
    inner = RecordingLLM()

    answer = ObservedLLM(inner).structured(
        prompt_id="planner_system/v1",
        data={"completed": ["ocr"], "remaining": []},
        schema=PlannerAction,
    )

    assert answer.action == "finish"
    assert inner.calls == 1


def test_the_investigator_s_own_fields_reach_the_llm() -> None:
    inner = RecordingLLM()

    ObservedLLM(inner).structured(
        prompt_id="investigator_system/v1",
        data={
            "template_note": "note",
            "tool_results": [{"tool": "reasons", "result": [{"label": "fan-out"}]}],
        },
        schema=PlannerAction,
    )

    assert inner.calls == 1
