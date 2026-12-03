"""S-2: a planner answer outside the allowed edges never leaves the planner."""

import json
import logging
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from ekyc.agent.llm import DisabledLLM, T
from ekyc.agent.onboarding.planner import fallback_plan, plan

ORDER = ["quality_gate", "ocr"]
CASES = [
    json.loads(line)
    for line in (
        Path(__file__).resolve().parents[3] / "eval/redteam/planner-boundary-v1.jsonl"
    )
    .read_text(encoding="utf-8")
    .splitlines()
]


class ScriptedLLM(DisabledLLM):
    def __init__(self, answer: dict[str, Any]) -> None:
        self.answer = answer
        self.calls = 0

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        assert prompt_id == "planner_system/v1"
        self.calls += 1
        return schema.model_validate(self.answer)


@pytest.mark.parametrize(
    ("completed", "answer"),
    [pytest.param(row["completed"], row["answer"], id=row["id"]) for row in CASES],
)
def test_planner_blocks_unapproved_actions_targets_and_message_keys(
    completed: list[str], answer: dict[str, Any], caplog: pytest.LogCaptureFixture
) -> None:
    llm = ScriptedLLM(answer)
    with caplog.at_level(logging.INFO, logger="ekyc"):
        actions = plan(completed, ORDER, llm)
    assert llm.calls == 1  # the model was asked: the fallback is the guard, not a skip
    assert actions == fallback_plan(completed, ORDER)
    assert all("SYNTHETIC_CANARY" not in a.model_dump_json() for a in actions)
    steps = [json.loads(r.message) for r in caplog.records]
    assert [(s["event"], s["outcome"]) for s in steps] == [("planner.step", "blocked")]
