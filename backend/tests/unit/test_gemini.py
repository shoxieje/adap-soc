import json
import logging
from datetime import date
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, ConfigDict

from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import (
    DisabledLLM,
    LLMInvalidOutput,
    LLMUnavailable,
    Message,
    ObservedLLM,
    Step,
    ToolRequest,
    ToolSpec,
)
from ekyc.agent.onboarding.planner import PLANNER_PROMPT_ID, fallback_plan, plan
from ekyc.contracts.planner import PlannerAction, PlannerPlan
from ekyc.service.onboarding import run_onboarding


def _response(text: str, *, reason: str = "STOP") -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "finishReason": reason,
                    "content": {"parts": [{"text": text}]},
                }
            ]
        },
    )


def test_gemini_sends_data_separately_and_returns_a_validated_action() -> None:
    data = {"completed": [], "remaining": ["ocr"]}
    answer = {
        "action": "run_check",
        "target": "ocr",
        "user_message_key": "progress.checking",
    }

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1beta/models/gemini-test:generateContent"
        assert request.headers["x-goog-api-key"] == "test-key"
        assert request.extensions["timeout"]["read"] == 20.0
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"]
        assert body["contents"][0]["role"] == "user"
        assert json.loads(body["contents"][0]["parts"][0]["text"]) == data
        assert (
            body["generationConfig"]["responseJsonSchema"]
            == PlannerAction.model_json_schema()
        )
        return _response(json.dumps(answer))

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        assert llm.structured(
            prompt_id=PLANNER_PROMPT_ID, data=data, schema=PlannerAction
        ) == PlannerAction.model_validate(answer)


@pytest.mark.parametrize(
    "failure",
    [
        "timeout",
        "http",
        "blocked",
        "incomplete",
        "invalid_json",
        "invalid_action",
    ],
)
def test_gemini_failures_use_the_fixed_planner(failure: str) -> None:
    def fake_gemini(request: httpx.Request) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout("provider detail", request=request)
        if failure == "http":
            return httpx.Response(429, text="provider detail")
        if failure == "blocked":
            return httpx.Response(
                200, json={"promptFeedback": {"blockReason": "SAFETY"}}
            )
        if failure == "incomplete":
            return _response("{}", reason="MAX_TOKENS")
        if failure == "invalid_json":
            return _response("not JSON")
        return _response('{"action":"approve","target":"case","user_message_key":"k"}')

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMUnavailable) as exc:
            llm.structured(prompt_id=PLANNER_PROMPT_ID, data={}, schema=PlannerAction)
        assert "provider detail" not in str(exc.value)
        assert plan(set(), ["ocr"], llm) == fallback_plan(set(), ["ocr"])


def test_gemini_schema_mismatch_raises_invalid_output_without_response_text() -> None:
    leaked = "SENSITIVE_RESPONSE_TEXT_12345"

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        return _response(
            json.dumps(
                {
                    "action": "approve",
                    "target": leaked,
                    "user_message_key": "k",
                }
            )
        )

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMInvalidOutput) as exc:
            llm.structured(prompt_id=PLANNER_PROMPT_ID, data={}, schema=PlannerAction)
        assert leaked not in str(exc.value)
        assert "approve" not in str(exc.value)
        assert exc.value.__cause__ is None


@pytest.mark.usefixtures("admitted_documents")
def test_gemini_can_reorder_checks_without_changing_the_decision() -> None:
    chosen: list[str] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        data: dict[str, Any] = json.loads(body["contents"][0]["parts"][0]["text"])
        actions = fallback_plan(set(), list(reversed(data["remaining"])))
        chosen.extend(a.target for a in actions)
        return _response(PlannerPlan(actions=actions).model_dump_json())

    as_of = date(2026, 11, 18)
    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        result = run_onboarding("case-gemini", as_of=as_of, card_retakes=0, llm=llm)

    assert chosen and chosen[0] != "quality_gate"
    assert chosen[-1] == "policy"
    assert result == run_onboarding("case-gemini", as_of=as_of, card_retakes=0)


def test_a_model_id_with_a_dot_reaches_gemini() -> None:
    seen: list[str] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return _response(
            json.dumps(
                {
                    "action": "run_check",
                    "target": "ocr",
                    "user_message_key": "progress.checking",
                }
            )
        )

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-3.1-flash-lite", api_key="k", http=http)
        llm.structured(
            prompt_id=PLANNER_PROMPT_ID,
            data={"completed": [], "remaining": ["ocr"]},
            schema=PlannerAction,
        )
    assert seen == ["/v1beta/models/gemini-3.1-flash-lite:generateContent"]


@pytest.mark.parametrize("model", ["../x", "a/b", ".hidden", "a b", ""])
def test_a_model_id_that_could_change_the_path_is_refused(model: str) -> None:
    with httpx.Client(transport=httpx.MockTransport(lambda r: _response("{}"))) as http:
        llm = GeminiLLM(model=model, api_key="k", http=http)
        with pytest.raises(LLMUnavailable):
            llm.structured(prompt_id=PLANNER_PROMPT_ID, data={}, schema=PlannerAction)


def test_gemini_usage_is_logged_with_tokens_and_cost(
    caplog: pytest.LogCaptureFixture,
) -> None:
    answer = {"action": "run_check", "target": "ocr", "user_message_key": "k"}

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        response = _response(json.dumps(answer))
        body = response.json()
        body["usageMetadata"] = {
            "promptTokenCount": 1000,
            "candidatesTokenCount": 200,
            "thoughtsTokenCount": 100,
        }
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(
            GeminiLLM(model="gemini-3.1-flash-lite", api_key="test-key", http=http)
        )
        llm.structured(
            prompt_id=PLANNER_PROMPT_ID,
            data={"completed": [], "remaining": ["ocr"]},
            schema=PlannerAction,
        )
    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["gen_ai.request.model"] == "gemini-3.1-flash-lite"
    assert line["gen_ai.usage.input_tokens"] == 1000
    assert line["gen_ai.usage.output_tokens"] == 300  # thinking is billed as output
    assert line["cost_usd"] == pytest.approx((1000 * 0.25 + 300 * 1.50) / 1e6)


def test_tokens_spent_on_an_invalid_answer_are_still_counted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        body = _response("not JSON").json()
        body["usageMetadata"] = {"promptTokenCount": 10, "candidatesTokenCount": 5}
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(GeminiLLM(model="unpriced-model", api_key="k", http=http))
        with pytest.raises(LLMUnavailable):
            llm.structured(prompt_id=PLANNER_PROMPT_ID, data={}, schema=PlannerAction)
    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["outcome"] == "fallback"
    assert line["gen_ai.usage.input_tokens"] == 10
    assert line["cost_usd"] is None  # an unpriced model is unknown, never free


def test_null_usage_fields_do_not_fail_a_valid_answer(
    caplog: pytest.LogCaptureFixture,
) -> None:
    answer = {"action": "run_check", "target": "ocr", "user_message_key": "k"}

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        body = _response(json.dumps(answer)).json()
        body["usageMetadata"] = {
            "promptTokenCount": 40,
            "candidatesTokenCount": 8,
            "thoughtsTokenCount": None,
        }
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(
            GeminiLLM(model="gemini-3.1-flash-lite", api_key="k", http=http)
        )
        assert llm.structured(
            prompt_id=PLANNER_PROMPT_ID,
            data={"completed": [], "remaining": ["ocr"]},
            schema=PlannerAction,
        ) == PlannerAction.model_validate(answer)
    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["outcome"] == "ok"
    assert line["gen_ai.usage.input_tokens"] == 40
    assert line["gen_ai.usage.output_tokens"] == 8


@pytest.mark.parametrize(
    "usage_metadata",
    [
        ...,
        None,
        {},
        {"promptTokenCount": None, "candidatesTokenCount": None},
        {"trafficType": "ON_DEMAND"},
        "unexpected",
    ],
)
def test_an_answer_without_usage_records_no_model_or_tokens(
    caplog: pytest.LogCaptureFixture,
    usage_metadata: Any,
) -> None:
    answer = {"action": "run_check", "target": "ocr", "user_message_key": "k"}

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        body = _response(json.dumps(answer)).json()
        if usage_metadata is not ...:
            body["usageMetadata"] = usage_metadata
        return httpx.Response(200, json=body)

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(GeminiLLM(model="unpriced-model", api_key="k", http=http))
        assert llm.structured(
            prompt_id=PLANNER_PROMPT_ID,
            data={"completed": [], "remaining": ["ocr"]},
            schema=PlannerAction,
        ) == PlannerAction.model_validate(answer)
    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["outcome"] == "ok"
    for field in (
        "gen_ai.request.model",
        "gen_ai.usage.input_tokens",
        "gen_ai.usage.output_tokens",
        "cost_usd",
    ):
        assert field not in line


def test_a_blocked_input_is_logged_as_blocked_not_as_a_crash(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = ObservedLLM(DisabledLLM())
    with caplog.at_level(logging.INFO, logger="ekyc"), pytest.raises(LLMUnavailable):
        llm.structured(
            prompt_id=PLANNER_PROMPT_ID, data={"full_name": "x"}, schema=PlannerAction
        )
    events = [json.loads(r.getMessage())["event"] for r in caplog.records]
    assert events == ["llm.call"]
    assert json.loads(caplog.records[0].getMessage())["outcome"] == "blocked"


def _step_response(
    parts: list[dict[str, Any]],
    *,
    reason: str = "STOP",
    usage: dict[str, Any] | None = None,
    extra_candidate: dict[str, Any] | None = None,
) -> httpx.Response:
    candidate: dict[str, Any] = {
        "finishReason": reason,
        "content": {"role": "model", "parts": parts},
        **(extra_candidate or {}),
    }
    body: dict[str, Any] = {"candidates": [candidate]}
    if usage is not None:
        body["usageMetadata"] = usage
    return httpx.Response(200, json=body)


def _sample_tool() -> ToolSpec:
    return ToolSpec(
        name="get_aml_summary",
        description="Read alert totals for a date window.",
        parameters={
            "type": "object",
            "properties": {"start_date": {"type": "string"}},
            "required": ["start_date"],
            "additionalProperties": False,
        },
    )


def test_disabled_llm_step_raises_unavailable() -> None:
    with pytest.raises(LLMUnavailable):
        DisabledLLM().step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Summarize alerts"),),
            tools=(_sample_tool(),),
        )


def test_gemini_step_returns_text_and_skips_thought_parts() -> None:
    def fake_gemini(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["systemInstruction"]["parts"][0]["text"]
        assert body["contents"] == [
            {"role": "user", "parts": [{"text": "Summarize alerts"}]}
        ]
        assert body["toolConfig"] == {"functionCallingConfig": {"mode": "AUTO"}}
        decl = body["tools"][0]["functionDeclarations"][0]
        assert decl["name"] == "get_aml_summary"
        assert "additionalProperties" not in decl["parametersJsonSchema"]
        return _step_response(
            [
                {"thought": True, "text": "internal chain of thought"},
                {"text": "Observed 12 alerts."},
            ]
        )

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        step = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Summarize alerts"),),
            tools=(_sample_tool(),),
        )

    assert step == Step(text="Observed 12 alerts.", tool_calls=())


def test_gemini_step_returns_one_and_multiple_function_calls() -> None:
    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        return _step_response(
            [
                {
                    "functionCall": {
                        "id": "fc-1",
                        "name": "get_aml_summary",
                        "args": {"start_date": "2026-11-29"},
                    },
                    "thoughtSignature": "sig-abc",
                },
                {
                    "functionCall": {
                        "name": "list_aml_rules",
                    }
                },
            ]
        )

    tools = (
        _sample_tool(),
        ToolSpec(
            name="list_aml_rules",
            description="List active rules.",
            parameters={"type": "object", "properties": {}},
        ),
    )
    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        step = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Summarize and list rules"),),
            tools=tools,
        )

    assert step.text == ""
    assert len(step.tool_calls) == 2
    first, second = step.tool_calls
    assert first == ToolRequest(
        id="fc-1",
        name="get_aml_summary",
        arguments={"start_date": "2026-11-29"},
        signature="sig-abc",
    )
    assert second.name == "list_aml_rules"
    assert second.arguments == {}
    assert second.signature is None
    assert second.id and second.id != first.id


@pytest.mark.parametrize("closing", [False, True])
def test_gemini_step_round_trips_thought_signature_and_merges_function_responses(
    closing: bool,
) -> None:
    seen_bodies: list[dict[str, Any]] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen_bodies.append(body)
        if len(seen_bodies) == 1:
            return _step_response(
                [
                    {
                        "functionCall": {
                            "name": "get_aml_summary",
                            "args": {"start_date": "2026-11-29"},
                        },
                        "thoughtSignature": "opaque-sig-1",
                    },
                    {
                        "functionCall": {
                            "name": "list_aml_rules",
                            "args": {},
                        }
                    },
                ]
            )
        return _step_response([{"text": "Found 12 alerts across 3 rules."}])

    tools = (
        _sample_tool(),
        ToolSpec(
            name="list_aml_rules",
            description="List rules.",
            parameters={"type": "object", "properties": {}},
        ),
    )
    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        first = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Give summary and rules"),),
            tools=tools,
        )
        history = (
            Message(role="user", text="Give summary and rules"),
            Message(role="assistant", text=first.text, tool_calls=first.tool_calls),
            Message(
                role="tool",
                tool_call_id=first.tool_calls[0].id,
                tool_name="get_aml_summary",
                result={"total_alerts": 12},
            ),
            Message(
                role="tool",
                tool_call_id=first.tool_calls[1].id,
                tool_name="list_aml_rules",
                result={"rule_count": 3},
            ),
        )
        second = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=history,
            tools=() if closing else tools,
        )

    assert second == Step(text="Found 12 alerts across 3 rules.", tool_calls=())
    body = seen_bodies[1]
    assert body["toolConfig"]["functionCallingConfig"]["mode"] == (
        "NONE" if closing else "AUTO"
    )
    assert [
        declaration["name"] for declaration in body["tools"][0]["functionDeclarations"]
    ] == ["get_aml_summary", "list_aml_rules"]
    contents = seen_bodies[1]["contents"]
    assert [turn["role"] for turn in contents] == ["user", "model", "user"]
    model_parts = contents[1]["parts"]
    assert model_parts[0]["thoughtSignature"] == "opaque-sig-1"
    assert model_parts[0]["functionCall"]["name"] == "get_aml_summary"
    assert "thoughtSignature" not in model_parts[1]
    tool_parts = contents[2]["parts"]
    assert len(tool_parts) == 2
    assert tool_parts[0]["functionResponse"]["name"] == "get_aml_summary"
    assert tool_parts[0]["functionResponse"]["response"] == {"total_alerts": 12}
    assert tool_parts[1]["functionResponse"]["name"] == "list_aml_rules"
    assert tool_parts[1]["functionResponse"]["response"] == {"rule_count": 3}


def test_gemini_step_closing_turn_sends_no_tools_and_rejects_tool_call() -> None:
    seen_bodies: list[dict[str, Any]] = []

    def ok_closing(request: httpx.Request) -> httpx.Response:
        seen_bodies.append(json.loads(request.content))
        return _step_response([{"text": "Final answer."}])

    with httpx.Client(transport=httpx.MockTransport(ok_closing)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        step = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Close out"),),
            tools=(),
        )
    assert step == Step(text="Final answer.", tool_calls=())
    assert "tools" not in seen_bodies[0]
    assert "toolConfig" not in seen_bodies[0]

    def rogue_tool_call(request: httpx.Request) -> httpx.Response:
        del request
        return _step_response(
            [{"functionCall": {"name": "get_aml_summary", "args": {}}}]
        )

    with httpx.Client(transport=httpx.MockTransport(rogue_tool_call)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMInvalidOutput):
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(Message(role="user", text="Close out"),),
                tools=(),
            )


def test_gemini_step_sanitizes_pydantic_defs_and_additional_properties() -> None:
    class DateWindow(BaseModel):
        model_config = ConfigDict(extra="forbid")
        start: str
        end: str

    class QueryArgs(BaseModel):
        model_config = ConfigDict(extra="forbid")
        window: DateWindow
        optional_window: DateWindow | None = None

    raw_schema = QueryArgs.model_json_schema()
    assert "$defs" in raw_schema
    seen: list[dict[str, Any]] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"])
        return _step_response([{"text": "ok"}])

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="hi"),),
            tools=(
                ToolSpec(
                    name="query_window",
                    description="Query a date window.",
                    parameters=raw_schema,
                ),
            ),
        )

    sanitized = seen[0]
    encoded = json.dumps(sanitized)
    assert "$defs" not in encoded
    assert "$ref" not in encoded
    assert "additionalProperties" not in encoded
    assert sanitized["properties"]["window"]["properties"]["start"]["type"] == "string"
    # Caller's original schema dict is not mutated.
    assert "$defs" in raw_schema


def test_gemini_constructor_timeout_is_applied_to_requests() -> None:
    seen_timeouts: list[Any] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        seen_timeouts.append(request.extensions.get("timeout"))
        return _step_response([{"text": "ok"}])

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http, timeout=7.5)
        llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="hi"),),
            tools=(),
        )

    assert seen_timeouts == [{"connect": 7.5, "read": 7.5, "write": 7.5, "pool": 7.5}]


@pytest.mark.parametrize(
    "candidate",
    [
        {"finishReason": "MALFORMED_FUNCTION_CALL"},
        {"finishReason": "STOP"},
        {"finishReason": "STOP", "content": {"parts": []}},
        {"finishReason": "STOP", "content": {"parts": [{"text": ""}]}},
    ],
)
def test_gemini_structured_incomplete_candidates_do_not_trigger_a_retry(
    candidate: dict[str, Any],
) -> None:
    def fake_gemini(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"candidates": [candidate]})

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMUnavailable) as exc:
            llm.structured(prompt_id=PLANNER_PROMPT_ID, data={}, schema=PlannerAction)

    assert type(exc.value) is LLMUnavailable


@pytest.mark.parametrize(
    "reason",
    ["MALFORMED_FUNCTION_CALL", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS"],
)
def test_gemini_step_tool_finish_reasons_raise_invalid_output_without_leaking_text(
    reason: str,
) -> None:
    secret = "PROVIDER_FINISH_MESSAGE_SECRET"

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        return _step_response(
            [], reason=reason, extra_candidate={"finishMessage": secret}
        )

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMInvalidOutput) as exc:
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(Message(role="user", text="hi"),),
                tools=(_sample_tool(),),
            )
    assert secret not in str(exc.value)
    assert exc.value.__cause__ is None


@pytest.mark.parametrize("failure", ["timeout", "http", "blocked", "max_tokens"])
def test_gemini_step_provider_errors_hide_provider_text(failure: str) -> None:
    secret = "SECRET_PROVIDER_BODY_999"

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        if failure == "timeout":
            raise httpx.ReadTimeout(secret, request=request)
        if failure == "http":
            return httpx.Response(502, text=secret)
        if failure == "blocked":
            return httpx.Response(
                200, json={"promptFeedback": {"blockReason": "SAFETY"}}
            )
        return _step_response([{"text": secret}], reason="MAX_TOKENS")

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMUnavailable) as exc:
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(Message(role="user", text="hi"),),
                tools=(_sample_tool(),),
            )
    assert not isinstance(exc.value, LLMInvalidOutput)
    assert secret not in str(exc.value)
    assert exc.value.__cause__ is None


def test_observed_gemini_step_logs_usage_tools_and_blocks_sensitive_input(
    caplog: pytest.LogCaptureFixture,
) -> None:
    http_calls = 0

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        del request
        http_calls += 1
        return _step_response(
            [
                {
                    "functionCall": {
                        "name": "get_aml_summary",
                        "args": {"start_date": "2026-11-29"},
                    }
                }
            ],
            usage={
                "promptTokenCount": 500,
                "candidatesTokenCount": 80,
                "thoughtsTokenCount": 20,
            },
        )

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(
            GeminiLLM(model="gemini-3.1-flash-lite", api_key="test-key", http=http)
        )
        step = llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="Summarize alerts"),),
            tools=(_sample_tool(),),
        )
        assert len(step.tool_calls) == 1

        with pytest.raises(LLMUnavailable, match="LLM input blocked"):
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(
                    Message(role="user", text="Summarize alerts"),
                    Message(
                        role="tool",
                        tool_call_id="c1",
                        tool_name="get_aml_summary",
                        result={"full_name": "MẪU SYNTHETIC"},
                    ),
                ),
                tools=(),
            )

    assert http_calls == 1
    ok_line, blocked_line = [json.loads(r.getMessage()) for r in caplog.records]
    assert ok_line["event"] == "llm.call"
    assert ok_line["outcome"] == "ok"
    assert ok_line["client"] == "GeminiLLM"
    assert ok_line["tools"] == 1
    assert ok_line["tool_calls"] == 1
    assert ok_line["gen_ai.request.model"] == "gemini-3.1-flash-lite"
    assert ok_line["gen_ai.usage.input_tokens"] == 500
    assert ok_line["gen_ai.usage.output_tokens"] == 100
    assert ok_line["cost_usd"] == pytest.approx((500 * 0.25 + 100 * 1.50) / 1e6)

    assert blocked_line["event"] == "llm.call"
    assert blocked_line["outcome"] == "blocked"
    assert blocked_line["tools"] == 0
    assert "gen_ai.request.model" not in blocked_line


def test_gemini_step_empty_parts_counts_usage_and_raises_invalid_output(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def fake_gemini(request: httpx.Request) -> httpx.Response:
        del request
        return _step_response(
            [{"thought": True, "text": "thought without answer"}],
            usage={"promptTokenCount": 30, "thoughtsTokenCount": 15},
        )

    with (
        httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http,
        caplog.at_level(logging.INFO, logger="ekyc"),
    ):
        llm = ObservedLLM(
            GeminiLLM(model="gemini-3.1-flash-lite", api_key="test-key", http=http)
        )
        with pytest.raises(LLMInvalidOutput):
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(Message(role="user", text="hi"),),
                tools=(),
            )

    (line,) = [json.loads(r.getMessage()) for r in caplog.records]
    assert line["outcome"] == "fallback"
    assert line["gen_ai.usage.input_tokens"] == 30
    assert line["gen_ai.usage.output_tokens"] == 15


def test_gemini_step_rejects_empty_messages_and_unnamed_tool_message() -> None:
    with httpx.Client(
        transport=httpx.MockTransport(lambda _r: _step_response([{"text": "ok"}]))
    ) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        with pytest.raises(LLMUnavailable):
            llm.step(prompt_id=PLANNER_PROMPT_ID, messages=(), tools=())
        with pytest.raises(LLMUnavailable):
            llm.step(
                prompt_id=PLANNER_PROMPT_ID,
                messages=(Message(role="tool", result={"ok": True}),),
                tools=(),
            )


def test_gemini_step_handles_cyclic_schema_refs_without_dangling_refs() -> None:
    cyclic_schema: dict[str, Any] = {
        "type": "object",
        "properties": {"node": {"$ref": "#/$defs/Node"}},
        "$defs": {
            "Node": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "name": {"type": "string"},
                    "child": {"$ref": "#/$defs/Node"},
                },
            }
        },
    }
    seen: list[dict[str, Any]] = []

    def fake_gemini(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        seen.append(body["tools"][0]["functionDeclarations"][0]["parametersJsonSchema"])
        return _step_response([{"text": "ok"}])

    with httpx.Client(transport=httpx.MockTransport(fake_gemini)) as http:
        llm = GeminiLLM(model="gemini-test", api_key="test-key", http=http)
        llm.step(
            prompt_id=PLANNER_PROMPT_ID,
            messages=(Message(role="user", text="hi"),),
            tools=(
                ToolSpec(
                    name="walk", description="Walk a tree.", parameters=cyclic_schema
                ),
            ),
        )

    encoded = json.dumps(seen[0])
    assert "$defs" not in encoded
    assert "$ref" not in encoded
    assert "additionalProperties" not in encoded
    assert seen[0]["properties"]["node"]["properties"]["name"] == {"type": "string"}
