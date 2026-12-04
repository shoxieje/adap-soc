from collections.abc import Mapping
from datetime import date
from typing import Any

import pytest
from langgraph.checkpoint.memory import InMemorySaver

from ekyc.agent.llm import DisabledLLM, T
from ekyc.checks.attempts import AttemptPattern
from ekyc.checks.blacklist import Blacklist, BlacklistEntry
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.decision import Decision
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_onboarding

CFG = CheckThreshold(direction="higher_is_riskier", threshold=None)
SYNTHETIC_ID = "000000000001"
DOB = date(2000, 1, 1)


def _input(**fields: str) -> CheckInput:
    return CheckInput(subject_id="case-synthetic", as_of=DOB, fields=fields)


@pytest.mark.parametrize("name", ["mau thu nghiem", "MẪU THỬ NGHIM", "Thử Nghiệm Mẫu"])
def test_blacklist_matches_synthetic_name_variants_and_keeps_only_row_reference(
    name: str,
) -> None:
    check = Blacklist((BlacklistEntry("synthetic-1", "Mẫu Thử Nghiệm", DOB),))
    result = check.run(
        _input(full_name=name, dob="01/01/2000", id_number=SYNTHETIC_ID), CFG
    )
    assert result.status == "hard_fail"
    assert result.evidence == {"matched_row_id": "synthetic-1"}


def test_blacklist_requires_matching_dob_and_recognised_id_when_listed() -> None:
    check = Blacklist(
        (BlacklistEntry("synthetic-1", "Mẫu Thử Nghiệm", DOB, SYNTHETIC_ID),)
    )
    assert (
        check.run(
            _input(
                full_name="Mẫu Thử Nghiệm", dob="2000-01-02", id_number=SYNTHETIC_ID
            ),
            CFG,
        ).status
        == "pass"
    )
    assert (
        check.run(
            _input(
                full_name="Mẫu Thử Nghiệm", dob="2000-01-01", id_number="000000000002"
            ),
            CFG,
        ).status
        == "pass"
    )
    assert check.run(_input(full_name="Mẫu Thử Nghiệm"), CFG).status == "error"


@pytest.mark.parametrize(("attempts", "status"), [(5, "pass"), (6, "fail")])
def test_attempt_check_flags_only_above_existing_daily_budget(
    attempts: int, status: str
) -> None:
    def history(id_number: str) -> int:
        assert id_number == SYNTHETIC_ID
        return attempts

    result = AttemptPattern(history, limit=5).run(
        _input(id_number="0000 0000 0001"), CFG
    )
    assert result.status == status
    assert result.evidence == {"attempts_24h": attempts, "limit": 5}


def test_attempt_check_does_not_count_missing_or_malformed_ids() -> None:
    def history(_id_number: str) -> int:
        pytest.fail("invalid ID must not reach history")

    check = AttemptPattern(history, limit=5)
    assert check.run(_input(), CFG).status == "error"
    assert check.run(_input(id_number="not a document"), CFG).status == "error"


@pytest.mark.usefixtures("admitted_documents")
def test_onboarding_runs_ocr_before_screening_and_counts_after_the_other_checks() -> (
    None
):
    completed: list[str] = []

    class Recorder:
        def record(
            self,
            inp: CheckInput,
            cfg: CheckThreshold,
            result: CheckResult,
            *,
            trace_id: str,
        ) -> None:
            del inp, cfg, trace_id
            completed.append(result.check)

    class ReversedPlanner(DisabledLLM):
        """Plans every check in reverse: the prerequisites still hold."""

        def structured(
            self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
        ) -> T:
            assert prompt_id == "planner_system/v1"
            assert SYNTHETIC_ID not in str(data)
            remaining = data["remaining"]
            actions = [
                {
                    "action": "run_check",
                    "target": name,
                    "user_message_key": "progress.checking",
                }
                for name in reversed(remaining)
            ] or [
                {
                    "action": "finish",
                    "target": "policy",
                    "user_message_key": "progress.done",
                }
            ]
            return schema.model_validate({"actions": actions})

    def read_fields() -> Mapping[str, str]:
        assert "ocr" in completed
        return {
            "id_number": SYNTHETIC_ID,
            "full_name": "Mau thu nghim",
            "dob": "2000-01-01",
        }

    def count_attempts(id_number: str) -> int:
        assert id_number == SYNTHETIC_ID and len(completed) == 11
        return 6

    result = run_onboarding(
        "case-synthetic",
        as_of=DOB,
        card_retakes=0,
        llm=ReversedPlanner(),
        recorder=Recorder(),
        read_card_fields=read_fields,
        count_attempts=count_attempts,
    )
    assert isinstance(result, Decision)
    assert result.outcome == "RED"
    assert {"BLACKLISTED", "SUSPICIOUS_ATTEMPTS"} <= set(result.flags)
    assert SYNTHETIC_ID not in result.model_dump_json()
    assert completed[-1] == "attempt_pattern" and len(completed) == 12
    for screening in ("cccd_rules", "blacklist", "duplicate_face"):
        assert completed.index("ocr") < completed.index(screening)


@pytest.mark.usefixtures("admitted_documents")
def test_resume_after_retake_rebuilds_the_check_results_for_one_session() -> None:
    saver = InMemorySaver()
    calls: list[str] = []

    def count_attempts(id_number: str) -> int:
        calls.append(id_number)
        return 1

    for retakes in (0, 1):
        decision = run_onboarding(
            "case-synthetic",
            as_of=DOB,
            card_retakes=retakes,
            read_card_fields=lambda: {"id_number": SYNTHETIC_ID},
            count_attempts=count_attempts,
            checkpointer=saver,
        )
        assert isinstance(decision, Decision)
    assert calls == [SYNTHETIC_ID, SYNTHETIC_ID]
