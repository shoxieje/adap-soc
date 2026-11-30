"""Every check run is recorded and logged: service.run_check, the CheckRun row, field encryption."""

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import date

import pytest

from app.check_runs import check_run_row
from app.models import CheckRun
from ekyc.agent.llm import DisabledLLM, LLMUnavailable, ObservedLLM
from ekyc.checks.base import StubCheck
from ekyc.contracts.check import CheckInput, CheckResult
from ekyc.contracts.planner import PlannerAction
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.service.onboarding import run_check, run_onboarding
from ekyc.storage.fields import FieldCipher, id_number_hash

INP = CheckInput(
    subject_id="case-1",
    as_of=date(2026, 11, 21),
    refs={"card_front": "cap-1"},
    fields={"full_name": "Trần Văn An"},
)
CFG = CheckThreshold(
    direction="higher_is_riskier",
    threshold=0.5,
    grey_zone=(0.5, 0.9),
    hard_threshold=0.9,
)


@dataclass
class Recorded:
    inp: CheckInput
    cfg: CheckThreshold
    result: CheckResult
    trace_id: str


class FakeRecorder:
    def __init__(self) -> None:
        self.rows: list[Recorded] = []

    def record(
        self,
        inp: CheckInput,
        cfg: CheckThreshold,
        result: CheckResult,
        *,
        trace_id: str,
    ) -> None:
        self.rows.append(Recorded(inp, cfg, result, trace_id))


@dataclass(frozen=True)
class Crashes:
    name: str = "forgery"
    number: int = 4

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        raise RuntimeError("boom: Trần Văn An")


# service.run_check


def test_every_run_is_recorded_with_its_input_and_thresholds() -> None:
    rec = FakeRecorder()
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=rec)
    assert [(r.inp, r.cfg, r.result) for r in rec.rows] == [(INP, CFG, res)]


def test_a_crashing_check_is_an_error_result_not_an_exception() -> None:
    rec = FakeRecorder()
    res = run_check(Crashes(), INP, CFG, recorder=rec)
    assert res.status == "error"
    assert res.score is None
    assert res.reasons == ["CHECK_CRASHED"]
    assert rec.rows[0].result == res


def test_one_json_log_line_per_run_without_field_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="ekyc.checks"):
        run_check(Crashes(), INP, CFG, recorder=None)
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    run = [line for line in lines if line["event"] == "check.run"]
    assert len(run) == 1
    assert run[0]["check"] == "forgery"
    assert run[0]["status"] == "error"
    assert {"trace_id", "case_id", "latency_ms", "timings_ms", "model_version"} <= set(
        run[0]
    )
    # neither the OCR fields nor the exception message (which may quote them) are logged
    assert "Trần" not in caplog.text
    crash = [line for line in lines if line["event"] == "check.run.crashed"]
    assert crash[0]["error_type"] == "RuntimeError"
    assert crash[0]["where"].startswith(
        "test_check_runs.py:"
    )  # file and line, no values


def test_all_checks_of_one_onboarding_run_share_a_trace_id() -> None:
    rec = FakeRecorder()
    run_onboarding("case-1", as_of=date(2026, 11, 21), card_retakes=0, recorder=rec)
    assert len(rec.rows) == 10
    assert len({r.trace_id for r in rec.rows}) == 1
    rec2 = FakeRecorder()
    run_onboarding("case-2", as_of=date(2026, 11, 21), card_retakes=0, recorder=rec2)
    assert rec2.rows[0].trace_id != rec.rows[0].trace_id


# the CheckRun row


def _row(
    res: CheckResult, *, key: str = "k", owner: uuid.UUID | None = None
) -> CheckRun:
    return check_run_row(
        INP, CFG, res, owner_id=owner, source="app", trace_id="t1", key=key
    )


def test_a_check_run_row_gives_back_the_exact_check_result() -> None:
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=None)
    row = _row(res, owner=uuid.uuid4())
    assert row.to_check_result() == res
    assert row.hard_threshold == 0.9
    assert row.input_refs == {"card_front": "cap-1"}
    assert "Trần" not in row.model_dump_json()  # fields are hashed, never stored here


def test_a_batch_or_eval_run_has_no_owner() -> None:
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=None)
    assert _row(res).owner_id is None


def test_the_input_hash_is_keyed_so_the_fields_cannot_be_guessed_back() -> None:
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=None)
    plain = hashlib.sha256(
        json.dumps(
            INP.model_dump(mode="json"), sort_keys=True, ensure_ascii=False
        ).encode()
    ).hexdigest()
    assert _row(res).input_hash != plain
    assert _row(res, key="k").input_hash != _row(res, key="k2").input_hash
    assert _row(res).input_hash == _row(res).input_hash


def test_the_content_hash_changes_when_the_score_changes() -> None:
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=None)
    a, b = _row(res), _row(res.model_copy(update={"score": 0.3}))
    assert a.content_hash != b.content_hash
    assert a.input_hash == b.input_hash


def test_a_cold_start_is_read_from_the_model_load_stage() -> None:
    res = run_check(StubCheck("forgery", 4), INP, CFG, recorder=None)
    cold = res.model_copy(update={"timings_ms": {"model_load": 900, "infer": 200}})
    assert not _row(res).cold_start
    assert _row(cold).cold_start


# card field encryption and the ID-number hash

RUN = uuid.UUID(int=1)


def test_a_field_value_round_trips_and_is_not_stored_in_clear() -> None:
    c = FieldCipher("test-key")
    blob = c.encrypt("Trần Văn An", check_run_id=RUN, field="full_name", column="ocr")
    assert "Trần".encode() not in blob
    assert c.decrypt(blob, check_run_id=RUN, field="full_name", column="ocr") == (
        "Trần Văn An"
    )


def test_a_field_value_moved_to_another_row_field_or_column_fails_to_decrypt() -> None:
    c = FieldCipher("test-key")
    blob = c.encrypt("079203001234", check_run_id=RUN, field="id_number", column="ocr")
    for run, field, column in [
        (uuid.UUID(int=2), "id_number", "ocr"),  # another row
        (RUN, "dob", "ocr"),  # another field
        (RUN, "id_number", "corrected"),  # swapped with the applicant's correction
    ]:
        with pytest.raises(ValueError):
            c.decrypt(blob, check_run_id=run, field=field, column=column)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        FieldCipher("other-key").decrypt(
            blob, check_run_id=RUN, field="id_number", column="ocr"
        )


def test_the_id_number_hash_is_keyed_and_ignores_spaces() -> None:
    assert id_number_hash("k", "079203001234") == id_number_hash("k", "0792 0300 1234")
    assert id_number_hash("k", "079203001234") != id_number_hash("k2", "079203001234")
    assert "079203001234" not in id_number_hash("k", "079203001234")


# ekyc.observe, for the work that is not a check


def test_an_llm_call_is_logged_with_its_outcome_and_never_its_data(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = ObservedLLM(DisabledLLM())
    with caplog.at_level(logging.INFO, logger="ekyc"), pytest.raises(LLMUnavailable):
        llm.structured(
            prompt_id="planner/v1", data={"name": "Trần Văn An"}, schema=PlannerAction
        )
    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["event"] == "llm.call" and line["outcome"] == "fallback"
    assert line["prompt_id"] == "planner/v1" and line["schema"] == "PlannerAction"
    assert {"trace_id", "latency_ms"} <= set(line)
    assert "Trần" not in caplog.text


def test_an_onboarding_run_logs_its_llm_calls_in_the_run_trace(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rec = FakeRecorder()
    with caplog.at_level(logging.INFO, logger="ekyc"):
        run_onboarding("case-3", as_of=date(2026, 11, 21), card_retakes=0, recorder=rec)
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    calls = [line for line in lines if line["event"] == "llm.call"]
    assert calls and {c["trace_id"] for c in calls} == {rec.rows[0].trace_id}


def test_an_onboarding_run_logs_workflow_and_agent_latency(
    caplog: pytest.LogCaptureFixture,
) -> None:
    rec = FakeRecorder()
    with caplog.at_level(logging.INFO, logger="ekyc"):
        run_onboarding("case-4", as_of=date(2026, 11, 21), card_retakes=0, recorder=rec)
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    (workflow,) = [line for line in lines if line["event"] == "onboarding.run"]
    assert workflow["case_id"] == "case-4"
    assert workflow["checks"] == 10
    assert workflow["outcome"] == "AMBER"
    assert workflow["trace_id"] == rec.rows[0].trace_id
    assert workflow["latency_ms"] >= 0
    assert {"agent", "policy"} <= workflow["timings_ms"].keys()
