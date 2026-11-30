import json
import logging
from datetime import date
from typing import Any

import httpx
import pytest

from ekyc.agent.gemini import GeminiLLM
from ekyc.agent.llm import DisabledLLM, LLMInvalidOutput, LLMUnavailable, ObservedLLM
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
