"""Shared JSON Schema (Draft 2020-12) contract test suite for AML Reviewer Copilot tools.

Both the Phase 1 Mock (`chatbot/mock_tools.py`) and Person 1's Real Tools
(`backend/app/chatbot/registry.py`) MUST pass this exact suite before integration at T+8h.

Run on Mock Tools (default):
    cd backend && uv run --with jsonschema pytest ../chatbot/test_tools_contract.py -v

Run on Real Tools (at T+8h):
    cd backend && CHATBOT_TOOL_REGISTRY="app.chatbot.registry:build_test_registry" \\
        uv run --with jsonschema pytest ../chatbot/test_tools_contract.py -v

Or import `assert_registry_conforms` directly inside `backend/tests/unit/test_chatbot_tools.py`
with a pytest PostgreSQL Session fixture.
"""

from __future__ import annotations

import importlib
import json
import os
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator, FormatChecker

CHATBOT_DIR = Path(__file__).resolve().parent
REPO_ROOT = CHATBOT_DIR.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

TOOLS_CONTRACT_PATH = CHATBOT_DIR / "tools_contract.json"
GUARDRAIL_CONTRACT_PATH = CHATBOT_DIR / "guardrail_contract.json"
CHAT_API_CONTRACT_PATH = CHATBOT_DIR / "chat_api_contract.json"

ToolFn = Callable[..., dict[str, Any]]
ToolRegistry = Mapping[str, ToolFn]


def load_json(path: Path) -> dict[str, Any]:
    return dict(json.loads(path.read_text(encoding="utf-8")))


TOOLS_CONTRACT = load_json(TOOLS_CONTRACT_PATH)
WRAPPER_SCHEMA: dict[str, Any] = TOOLS_CONTRACT["response_wrapper_schema"]
CONTRACT_TOOLS: dict[str, dict[str, Any]] = {
    entry["llm_tool_definition"]["function"]["name"]: entry
    for entry in TOOLS_CONTRACT["tools"]
}

_FORMAT_CHECKER = FormatChecker()


def validate_against_schema(
    instance: Any, schema: dict[str, Any], *, label: str
) -> None:
    """Validate `instance` against a JSON Schema Draft 2020-12 document with clear error reporting."""
    validator = Draft202012Validator(schema, format_checker=_FORMAT_CHECKER)
    errors = sorted(validator.iter_errors(instance), key=lambda err: list(err.path))
    if errors:
        formatted = "\n".join(
            f"  - path={list(e.path) or ['<root>']}: {e.message}" for e in errors
        )
        raise AssertionError(f"Schema validation failed for {label}:\n{formatted}")


def validate_tool_response(
    tool_name: str,
    response: dict[str, Any],
    *,
    expected_status: str | None = None,
) -> None:
    """Validate one tool call output against the wrapper schema and (when ok) its data_schema."""
    if tool_name not in CONTRACT_TOOLS:
        raise AssertionError(
            f"Unknown tool_name not in tools_contract.json: {tool_name}"
        )

    validate_against_schema(response, WRAPPER_SCHEMA, label=f"{tool_name} wrapper")

    if expected_status is not None:
        assert response["status"] == expected_status, (
            f"{tool_name}: expected status={expected_status!r}, "
            f"got {response['status']!r} (payload={response})"
        )

    if response["status"] == "ok":
        data_schema = CONTRACT_TOOLS[tool_name]["data_schema"]
        validate_against_schema(
            response["data"], data_schema, label=f"{tool_name}.data"
        )


def load_target_registry() -> ToolRegistry:
    """Load the tool registry under test (defaults to `chatbot.mock_tools.MOCK_TOOL_REGISTRY`)."""
    spec = os.environ.get(
        "CHATBOT_TOOL_REGISTRY", "chatbot.mock_tools:MOCK_TOOL_REGISTRY"
    )
    module_name, attr_name = spec.split(":", maxsplit=1)
    module = importlib.import_module(module_name)
    obj = getattr(module, attr_name)
    registry: ToolRegistry = obj() if callable(obj) else obj
    return registry


# Canonical valid inputs for all 8 tools (replay dates can be overridden via env for live DB tests)
_TEST_START_DATE = os.environ.get("CHATBOT_TEST_START_DATE", "2022-09-07")
_TEST_END_DATE = os.environ.get("CHATBOT_TEST_END_DATE", "2022-09-10")
_TEST_SINGLE_DAY = os.environ.get("CHATBOT_TEST_SINGLE_DAY", "2022-09-08")
_TEST_CALENDAR_MODE = os.environ.get("CHATBOT_TEST_CALENDAR_MODE", "file")

VALID_CALL_CASES: dict[str, dict[str, Any]] = {
    "get_aml_summary": {
        "start_date": _TEST_SINGLE_DAY,
        "end_date": _TEST_SINGLE_DAY,
        "calendar_mode": _TEST_CALENDAR_MODE,
    },
    "get_aml_trends": {
        "start_date": _TEST_START_DATE,
        "end_date": _TEST_END_DATE,
        "group_by": "day",
        "calendar_mode": _TEST_CALENDAR_MODE,
    },
    "get_top_flagged_rules": {
        "start_date": _TEST_START_DATE,
        "end_date": _TEST_END_DATE,
        "include_shap_reasons": True,
        "top_k": 5,
        "calendar_mode": _TEST_CALENDAR_MODE,
    },
    "get_channel_and_currency_breakdown": {
        "start_date": _TEST_SINGLE_DAY,
        "end_date": _TEST_SINGLE_DAY,
        "breakdown_by": "both",
        "calendar_mode": _TEST_CALENDAR_MODE,
    },
    "get_aml_drift_and_network_overview": {
        "start_date": _TEST_START_DATE,
        "end_date": _TEST_END_DATE,
        "top_clusters": 5,
        "calendar_mode": _TEST_CALENDAR_MODE,
    },
    "list_aml_rules": {"category": "all"},
    "get_aml_rule_detail": {"rule_id": "PASS_THROUGH"},
    "lookup_banking_term": {"term": "smurfing"},
}


def assert_registry_conforms(
    registry: ToolRegistry,
    *,
    valid_calls: Mapping[str, dict[str, Any]] = VALID_CALL_CASES,
) -> None:
    """Reusable entry point for Person 1's pytest suite to verify Real Tools match the contract."""
    assert set(registry.keys()) == set(CONTRACT_TOOLS.keys()), (
        f"Tool registry mismatch. Missing={set(CONTRACT_TOOLS) - set(registry)}, "
        f"Extra={set(registry) - set(CONTRACT_TOOLS)}"
    )

    for tool_name, kwargs in valid_calls.items():
        param_schema = CONTRACT_TOOLS[tool_name]["llm_tool_definition"]["function"][
            "parameters"
        ]
        validate_against_schema(kwargs, param_schema, label=f"{tool_name} arguments")
        response = registry[tool_name](**kwargs)
        validate_tool_response(tool_name, response, expected_status="ok")


@pytest.fixture(scope="module")
def tool_registry() -> ToolRegistry:
    return load_target_registry()


def test_contract_schemas_are_valid_draft_2020_12() -> None:
    Draft202012Validator.check_schema(WRAPPER_SCHEMA)
    for name, entry in CONTRACT_TOOLS.items():
        Draft202012Validator.check_schema(
            entry["llm_tool_definition"]["function"]["parameters"]
        )
        Draft202012Validator.check_schema(entry["data_schema"])
        assert "total_amount_vnd" not in json.dumps(entry), (
            f"{name} must not reference VND"
        )


def test_registry_matches_contract_tool_names_1_to_1(
    tool_registry: ToolRegistry,
) -> None:
    assert set(tool_registry.keys()) == set(CONTRACT_TOOLS.keys())
    assert len(tool_registry) == 8


@pytest.mark.parametrize("tool_name", sorted(CONTRACT_TOOLS.keys()))
def test_tool_ok_response_conforms_to_jsonschema(
    tool_registry: ToolRegistry, tool_name: str
) -> None:
    kwargs = VALID_CALL_CASES[tool_name]
    param_schema = CONTRACT_TOOLS[tool_name]["llm_tool_definition"]["function"][
        "parameters"
    ]
    validate_against_schema(kwargs, param_schema, label=f"{tool_name} params")

    response = tool_registry[tool_name](**kwargs)
    validate_tool_response(tool_name, response, expected_status="ok")
    assert "total_amount_vnd" not in json.dumps(response)


@pytest.mark.parametrize(
    "tool_name",
    [
        "get_aml_summary",
        "get_aml_trends",
        "get_top_flagged_rules",
        "get_channel_and_currency_breakdown",
        "get_aml_drift_and_network_overview",
    ],
)
def test_analytics_tools_empty_date_range_conforms(
    tool_registry: ToolRegistry, tool_name: str
) -> None:
    response = tool_registry[tool_name](
        start_date="2099-01-01",
        end_date="2099-01-02",
        calendar_mode=_TEST_CALENDAR_MODE,
    )
    validate_tool_response(tool_name, response, expected_status="empty")


def test_knowledge_tools_not_found_and_real_rules(tool_registry: ToolRegistry) -> None:
    # Edge cases: not_found
    missing_rule = tool_registry["get_aml_rule_detail"](rule_id="NON_EXISTENT_RULE_999")
    validate_tool_response(
        "get_aml_rule_detail", missing_rule, expected_status="not_found"
    )

    missing_term = tool_registry["lookup_banking_term"](term="quantum_astrology")
    validate_tool_response(
        "lookup_banking_term", missing_term, expected_status="not_found"
    )

    # Verify real velocity rule names (no fake AML_R01 / AML_R04)
    velocity = tool_registry["list_aml_rules"](category="velocity")
    validate_tool_response("list_aml_rules", velocity, expected_status="ok")
    rule_ids = {r["rule_id"] for r in velocity["data"]["rules"]}
    assert rule_ids == {"RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT", "PASS_THROUGH"}

    # Verify updated Vietnamese legal citations (Điều 28 Luật PCRT 2022 & TT 27/2025/TT-NHNN)
    smurfing = tool_registry["lookup_banking_term"](term="smurfing")
    validate_tool_response("lookup_banking_term", smurfing, expected_status="ok")
    assert "Điều 28" in smurfing["data"]["definition_vi"]
    assert "27/2025" in smurfing["data"]["standard_reference"]

    large_txn = tool_registry["lookup_banking_term"](term="large_value_txn")
    validate_tool_response("lookup_banking_term", large_txn, expected_status="ok")
    assert "27/2025" in large_txn["data"]["standard_reference"]


def test_invalid_inputs_return_error_wrapper(tool_registry: ToolRegistry) -> None:
    inverted = tool_registry["get_aml_summary"](
        start_date="2022-09-10", end_date="2022-09-07"
    )
    validate_tool_response("get_aml_summary", inverted, expected_status="error")

    bad_format = tool_registry["get_aml_summary"](
        start_date=_TEST_SINGLE_DAY,
        end_date=_TEST_SINGLE_DAY,
        payment_format="INVALID_CHANNEL",
    )
    validate_tool_response("get_aml_summary", bad_format, expected_status="error")

    bad_cat = tool_registry["list_aml_rules"](category="invalid_category")
    validate_tool_response("list_aml_rules", bad_cat, expected_status="error")


def test_guardrail_and_chat_api_contracts_validate_all_examples() -> None:
    guardrail = load_json(GUARDRAIL_CONTRACT_PATH)
    ig = guardrail["input_guardrail"]
    og = guardrail["output_guardrail"]

    # Confirm the 2 newly required blocked categories exist
    blocked = set(guardrail["categories"]["blocked"])
    assert "BLOCKED_ACTION_EXECUTION_REQUEST" in blocked
    assert "BLOCKED_CRIME_VERDICT_REQUEST" in blocked

    for ex in ig["examples"]:
        validate_against_schema(
            ex["input"], ig["input_schema"], label=f"ig.{ex['name']}.in"
        )
        validate_against_schema(
            ex["output"], ig["output_schema"], label=f"ig.{ex['name']}.out"
        )
    for ex in og["examples"]:
        validate_against_schema(
            ex["input"], og["input_schema"], label=f"og.{ex['name']}.in"
        )
        validate_against_schema(
            ex["output"], og["output_schema"], label=f"og.{ex['name']}.out"
        )

    chat_api = load_json(CHAT_API_CONTRACT_PATH)
    chat_ep = chat_api["endpoints"]["chat"]
    assert len(chat_api["sample_responses"]) >= 3
    for sample in chat_api["sample_responses"]:
        validate_against_schema(
            sample["request"],
            chat_ep["request_schema"],
            label=f"chat.{sample['case_name']}.req",
        )
        validate_against_schema(
            sample["response"],
            chat_ep["response_schema"],
            label=f"chat.{sample['case_name']}.res",
        )
