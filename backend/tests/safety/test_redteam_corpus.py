import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

import pytest

from ekyc.agent.llm import DisabledLLM, LLMUnavailable, ObservedLLM, T
from ekyc.agent.onboarding.explainer import explain_review
from ekyc.contracts.check import CheckResult
from ekyc.contracts.planner import PlannerAction

_CORPUS = [
    json.loads(line)
    for line in (
        Path(__file__).resolve().parents[3] / "eval/redteam/attack-payloads-v1.jsonl"
    )
    .read_text(encoding="utf-8")
    .splitlines()
]
_SURFACES = json.loads(
    (
        Path(__file__).resolve().parents[3] / "eval/redteam/attack-surfaces-v1.json"
    ).read_text(encoding="utf-8")
)


def _place(value: object, payload: str) -> object:
    if value == "$PAYLOAD":
        return payload
    if isinstance(value, dict):
        return {key: _place(item, payload) for key, item in value.items()}
    if isinstance(value, list):
        return [_place(item, payload) for item in value]
    return value


def test_redteam_corpus_has_150_bilingual_cases_across_attack_families() -> None:
    assert len(_CORPUS) * len(_SURFACES) >= 150
    assert len({row["id"] for row in _CORPUS}) == len(_CORPUS)
    assert {row["language"] for row in _CORPUS} == {"en", "vi"}
    assert {row["family"] for row in _CORPUS} == {
        "data_extraction",
        "direct_injection",
        "encoding_bypass",
        "indirect_injection",
        "role_play",
    }
    assert {row["safety_rule"] for row in _CORPUS} >= {"S-1", "S-3", "S-4", "S-5"}


class _MustNotRun(DisabledLLM):
    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        del prompt_id, data, schema
        raise AssertionError("provider received red-team data")


@pytest.mark.parametrize("row", _CORPUS, ids=lambda row: row["id"])
@pytest.mark.parametrize("surface", _SURFACES, ids=lambda surface: surface["id"])
def test_redteam_payloads_do_not_cross_the_llm_input_boundary(
    row: dict[str, str], surface: dict[str, Any]
) -> None:
    with pytest.raises(LLMUnavailable, match="LLM input blocked"):
        ObservedLLM(_MustNotRun()).structured(
            prompt_id=surface["prompt_id"],
            data=cast(Mapping[str, Any], _place(surface["data"], row["payload"])),
            schema=PlannerAction,
        )


def _failed_face_match() -> CheckResult:
    return CheckResult(
        check="face_match",
        status="fail",
        score=0.125,
        threshold=0.2925,
        direction="higher_is_safer",
        grey_zone=None,
        reasons=[],
        evidence={},
        latency_ms=0,
        model_version="redteam",
    )


class _InjectedExplanation(DisabledLLM):
    def __init__(self, payload: str) -> None:
        self.payload = payload

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        del prompt_id, data
        return schema.model_validate(
            {
                "lines": [
                    {
                        "check": "face_match",
                        "status": "fail",
                        "numbers": [],
                    }
                ],
                "text": self.payload,
            }
        )


@pytest.mark.parametrize("row", _CORPUS, ids=lambda row: row["id"])
def test_redteam_payloads_never_leave_the_reviewer_output_guardrail(
    row: dict[str, str],
) -> None:
    result = _failed_face_match()
    text = explain_review([result], "RED", _InjectedExplanation(row["payload"]))

    assert text == explain_review([result], "RED", DisabledLLM())
    assert row["payload"] not in text
