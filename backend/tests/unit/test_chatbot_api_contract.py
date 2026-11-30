"""Contract tests for `ekyc.contracts.chatbot_api`, JSON contract docs, and wired tools.

Complements M3/Person 1's `tests/unit/test_chatbot_contract.py` (which owns the 8 tool
contracts in `ekyc.contracts.chatbot`) without touching it:
1. Validates all examples in `chatbot/guardrail_contract.json` and `chatbot/chat_api_contract.json`
   against `ekyc.contracts.chatbot_api`.
2. Verifies the 5 mock 2A tools (`app.chatbot.mock_tools`) and 3 real 2B tools
   (`app.chatbot.tools_knowledge`) all pass `validate_tool_output` against Person 1's `TOOL_MODELS`.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from app.chatbot.mock_tools import MOCK_TOOL_REGISTRY
from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    list_aml_rules,
    lookup_banking_term,
)
from ekyc.contracts.chatbot import TOOL_MODELS
from ekyc.contracts.chatbot_api import (
    ALLOWED_CATEGORIES,
    BLOCKED_CATEGORIES,
    ChatFeedbackRequest,
    ChatFeedbackResponse,
    ChatRequest,
    ChatResponse,
    InputGuardrailIn,
    InputGuardrailOut,
    OutputGuardrailOut,
    validate_tool_output,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
CHATBOT_DIR = REPO_ROOT / "chatbot"

_CANONICAL_CALLS: dict[str, dict[str, Any]] = {
    "get_aml_summary": {
        "start_date": "2022-09-08",
        "end_date": "2022-09-08",
        "calendar_mode": "file",
    },
    "get_aml_trends": {
        "start_date": "2022-09-07",
        "end_date": "2022-09-10",
        "group_by": "day",
        "calendar_mode": "file",
    },
    "get_top_flagged_rules": {
        "start_date": "2022-09-07",
        "end_date": "2022-09-10",
        "include_shap_reasons": True,
        "top_k": 5,
        "calendar_mode": "file",
    },
    "get_channel_and_currency_breakdown": {
        "start_date": "2022-09-08",
        "end_date": "2022-09-08",
        "breakdown_by": "both",
        "calendar_mode": "file",
    },
    "get_aml_drift_and_network_overview": {
        "start_date": "2022-09-07",
        "end_date": "2022-09-10",
        "top_clusters": 5,
        "calendar_mode": "file",
    },
    "list_aml_rules": {"category": "all"},
    "get_aml_rule_detail": {"rule_id": "PASS_THROUGH"},
    "lookup_banking_term": {"term": "smurfing"},
}


def test_wired_registry_conforms_to_person1_tool_contracts() -> None:
    wired: dict[str, Callable[..., dict[str, Any]]] = {
        **MOCK_TOOL_REGISTRY,
        "list_aml_rules": list_aml_rules,
        "get_aml_rule_detail": get_aml_rule_detail,
        "lookup_banking_term": lookup_banking_term,
    }
    assert set(wired) == set(TOOL_MODELS)
    for name, kwargs in _CANONICAL_CALLS.items():
        param_model, _ = TOOL_MODELS[name]
        param_model.model_validate(kwargs)
        validate_tool_output(name, wired[name](**kwargs), expected_status="ok")
        validate_tool_output(
            name, MOCK_TOOL_REGISTRY[name](**kwargs), expected_status="ok"
        )


def test_trends_all_group_by_modes_conform_to_person1_contract() -> None:
    for group_by in ("day", "velocity_rule", "payment_format", "currency"):
        res = MOCK_TOOL_REGISTRY["get_aml_trends"](
            start_date="2022-09-07",
            end_date="2022-09-10",
            group_by=group_by,
            calendar_mode="file",
        )
        validate_tool_output("get_aml_trends", res, expected_status="ok")


def test_guardrail_and_chat_api_contract_docs_validate() -> None:
    tools_doc = json.loads(
        (CHATBOT_DIR / "tools_contract.json").read_text(encoding="utf-8")
    )
    doc_tool_names = {
        t["llm_tool_definition"]["function"]["name"] for t in tools_doc["tools"]
    }
    assert doc_tool_names == set(TOOL_MODELS)

    guardrail_doc = json.loads(
        (CHATBOT_DIR / "guardrail_contract.json").read_text(encoding="utf-8")
    )
    assert set(guardrail_doc["categories"]["allowed"]) == ALLOWED_CATEGORIES
    assert set(guardrail_doc["categories"]["blocked"]) == BLOCKED_CATEGORIES
    for ex in guardrail_doc["input_guardrail"]["examples"]:
        InputGuardrailIn.model_validate(ex["input"])
        InputGuardrailOut.model_validate(ex["output"])
    for ex in guardrail_doc["output_guardrail"]["examples"]:
        OutputGuardrailOut.model_validate(ex["output"])

    chat_doc = json.loads(
        (CHATBOT_DIR / "chat_api_contract.json").read_text(encoding="utf-8")
    )
    for sample in chat_doc["sample_responses"]:
        ChatRequest.model_validate(sample["request"])
        ChatResponse.model_validate(sample["response"])
    ChatFeedbackRequest.model_validate({"message_id": "m-1", "rating": "up"})
    ChatFeedbackResponse.model_validate({"saved": True, "message_id": "m-1"})
