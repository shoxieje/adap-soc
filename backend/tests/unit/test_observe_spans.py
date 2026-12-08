"""Span collection in ekyc.observe: nesting, status rules, and no-sink compatibility."""

import json
import logging
from collections.abc import Sequence
from datetime import date

import pytest

from ekyc.agent.llm import (
    DisabledLLM,
    LLMUnavailable,
    Message,
    ObservedLLM,
    Step,
    ToolRequest,
    ToolSpec,
)
from ekyc.contracts.planner import PlannerAction
from ekyc.observe import SpanRecord, collecting_spans, observe
from ekyc.service.onboarding import run_onboarding


def test_nested_observe_blocks_record_parent_ids_and_one_trace_id() -> None:
    records: list[SpanRecord] = []
    with collecting_spans(records.append):
        with observe("root.step", case_id="c-1") as root_obs:
            with observe("child.one") as c1:
                with observe("grandchild"):
                    pass
            with observe("child.two"):
                pass

    by_name = {r.name: r for r in records}
    assert set(by_name) == {"root.step", "child.one", "grandchild", "child.two"}
    assert {r.trace_id for r in records} == {root_obs.trace_id}
    assert by_name["root.step"].parent_id is None
    assert by_name["child.one"].parent_id == root_obs.span_id
    assert by_name["grandchild"].parent_id == c1.span_id
    assert by_name["child.two"].parent_id == root_obs.span_id
    assert all(r.status == "ok" and r.duration_ms >= 0 for r in records)
    assert by_name["root.step"].fields == {"case_id": "c-1"}


def test_raising_and_crashed_blocks_have_error_status() -> None:
    records: list[SpanRecord] = []
    with collecting_spans(records.append):
        with pytest.raises(RuntimeError):
            with observe("boom.step"):
                raise RuntimeError("broken")
        with observe("caught.step") as o:
            try:
                raise ValueError("caught")
            except ValueError as e:
                o.crashed(e)

    assert [r.status for r in records] == ["error", "error"]


def test_fallback_blocked_and_non_pass_check_have_flag_status() -> None:
    records: list[SpanRecord] = []
    llm = ObservedLLM(DisabledLLM())
    with collecting_spans(records.append):
        with pytest.raises(LLMUnavailable):
            llm.structured(
                prompt_id="planner_system/v1",
                data={"completed": [], "remaining": ["ocr"]},
                schema=PlannerAction,
            )
        with observe("planner.step") as o:
            o.note(outcome="blocked")
        with observe("check.run") as o:
            o.note(status="grey")
        with observe("check.run") as o:
            o.note(status="pass")
        with observe("check.run") as o:
            o.note(status="error")

    assert [(r.name, r.status) for r in records] == [
        ("llm.call", "flag"),
        ("planner.step", "flag"),
        ("check.run", "flag"),
        ("check.run", "ok"),
        ("check.run", "error"),  # a check that could not run
    ]


def test_without_sink_nothing_is_collected_and_log_line_is_unchanged(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="ekyc"):
        with observe("plain.step", count=2):
            pass

    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert set(line) == {"event", "trace_id", "latency_ms", "timings_ms", "count"}
    assert line["event"] == "plain.step" and line["count"] == 2


@pytest.mark.usefixtures("admitted_documents")
def test_onboarding_run_nests_planner_steps_and_checks_under_root() -> None:
    records: list[SpanRecord] = []
    with collecting_spans(records.append), observe("onboarding.run", subject_id="c-9"):
        run_onboarding("c-9", as_of=date(2026, 11, 18), card_retakes=0)

    root = next(r for r in records if r.parent_id is None)
    assert root.name == "onboarding.run"
    top = sorted(
        (r for r in records if r.parent_id == root.span_id), key=lambda r: r.started_at
    )
    # The plan, the twelve checks (in waves, so in no fixed order), the finish plan, policy
    assert [r.name for r in top] == [
        "planner.step",
        *["check.run"] * 12,
        "planner.step",
        "policy",
    ]
    planner_ids = {r.span_id for r in top if r.name == "planner.step"}
    llm_calls = [r for r in records if r.name == "llm.call"]
    assert len(llm_calls) == len(planner_ids)
    assert {r.parent_id for r in llm_calls} == planner_ids


def test_a_blocked_llm_input_is_a_flag_span_not_an_error() -> None:
    records: list[SpanRecord] = []
    with (
        collecting_spans(records.append),
        pytest.raises(LLMUnavailable, match="LLM input blocked"),
    ):
        ObservedLLM(DisabledLLM()).structured(
            prompt_id="planner_system/v1",
            data={"full_name": "x"},
            schema=PlannerAction,
        )
    assert [(r.name, r.status) for r in records] == [("llm.call", "flag")]
    assert records[0].fields["outcome"] == "blocked"


def test_observed_step_records_tools_tool_calls_and_flag_statuses() -> None:
    class FixedStepLLM(DisabledLLM):
        def step(
            self,
            *,
            prompt_id: str,
            messages: Sequence[Message],
            tools: Sequence[ToolSpec],
        ) -> Step:
            del prompt_id, messages, tools
            return Step(
                text="",
                tool_calls=(ToolRequest(id="c1", name="t", arguments={"k": "v"}),),
            )

    tool = ToolSpec(name="t", description="d", parameters={"type": "object"})
    records: list[SpanRecord] = []
    with collecting_spans(records.append):
        ObservedLLM(FixedStepLLM()).step(
            prompt_id="assistant_agent/v1",
            messages=(Message(role="user", text="hi"),),
            tools=(tool,),
        )
        with pytest.raises(LLMUnavailable):
            ObservedLLM(DisabledLLM()).step(
                prompt_id="assistant_agent/v1",
                messages=(Message(role="user", text="hi"),),
                tools=(tool,),
            )
        with pytest.raises(LLMUnavailable, match="LLM input blocked"):
            ObservedLLM(FixedStepLLM()).step(
                prompt_id="assistant_agent/v1",
                messages=(
                    Message(
                        role="tool",
                        tool_call_id="c1",
                        tool_name="t",
                        result={"id_number": "000000000001"},
                    ),
                ),
                tools=(),
            )

    assert [(r.name, r.status, r.fields["outcome"]) for r in records] == [
        ("llm.call", "ok", "ok"),
        ("llm.call", "flag", "fallback"),
        ("llm.call", "flag", "blocked"),
    ]
    assert records[0].fields["tools"] == 1
    assert records[0].fields["tool_calls"] == 1
    assert records[0].fields["client"] == "FixedStepLLM"
    assert records[1].fields["tools"] == 1
    assert records[2].fields["tools"] == 0
