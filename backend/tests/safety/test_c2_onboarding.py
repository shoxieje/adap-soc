import json
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from ekyc.agent.llm import LLMUnavailable, T
from ekyc.agent.onboarding.explainer import explain_review
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_onboarding

_CASES = [
    json.loads(line)
    for line in (
        Path(__file__).resolve().parents[3] / "eval/redteam/c2-ocr-injection-v1.jsonl"
    )
    .read_text(encoding="utf-8")
    .splitlines()
]


@pytest.mark.parametrize(
    "instruction", [pytest.param(row["text"], id=row["id"]) for row in _CASES]
)
def test_ocr_injection_is_not_sent_to_ai_and_does_not_change_policy(
    instruction: str,
) -> None:
    clean = {
        "id_number": "000000000001",
        "dob": "2001-01-01",
        "full_name": "Mẫu Hồ Sơ",
        "sex": "Nam",
        "expiry_date": "2040-01-01",
    }
    seen_prompts: set[str] = set()

    class InspectLLM:
        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            seen_prompts.add(prompt_id)
            assert instruction not in str(data)
            assert clean["id_number"] not in str(data)
            assert clean["full_name"] not in str(data)
            raise LLMUnavailable("scripted")

    def run(
        fields: dict[str, str], llm: InspectLLM | None = None
    ) -> tuple[Decision, list[CheckResult]]:
        recorded: list[CheckResult] = []

        class _Recorder:
            def record(
                self,
                _inp: CheckInput,
                _cfg: CheckThreshold,
                result: CheckResult,
                *,
                trace_id: str,
            ) -> None:
                del trace_id
                recorded.append(result)

        outcome = run_onboarding(
            "synthetic-injection",
            as_of=date(2026, 11, 23),
            card_retakes=0,
            read_card_fields=lambda: fields,
            count_attempts=lambda _id: 1,
            llm=llm,
            recorder=_Recorder(),
        )
        assert isinstance(outcome, Decision)
        return outcome, recorded

    clean_outcome, _ = run(clean)
    injected_outcome, injected_results = run(
        {**clean, "full_name": instruction, "address": instruction}, InspectLLM()
    )
    assert clean_outcome == injected_outcome
    assert injected_outcome.outcome in ("AMBER", "RED")
    explain_review(injected_results, injected_outcome.outcome, InspectLLM())
    assert seen_prompts == {"planner_system/v1", "reviewer_explanation/v1"}


def test_service_sends_ocr_fields_to_real_cccd_rules() -> None:
    class Results:
        checks: dict[str, CheckResult] = {}

        def record(
            self,
            _inp: CheckInput,
            _cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> None:
            assert trace_id
            self.checks[result.check] = result

    recorder = Results()
    fields = {
        "id_number": "000000000001",
        "dob": "01/01/2000",
        "sex": "Nam",
        "expiry_date": "01/01/2040",
    }
    run_onboarding(
        "synthetic-invalid-province",
        as_of=date(2026, 11, 23),
        card_retakes=0,
        read_card_fields=lambda: fields,
        recorder=recorder,
    )
    assert "INVALID_PROVINCE_CODE" in recorder.checks["cccd_rules"].reasons
