"""Pydantic contract tests for AML Reviewer Copilot (runs in `make check`, no DB, no jsonschema).

Validates:
1. All 8 tool contracts in `ekyc.contracts.chatbot` (`TOOL_PARAM_MODELS`, `TOOL_DATA_MODELS`,
   `ToolResponse`, `ToolMeta` consistent keys, `DecimalStr`, `_OrderedDateRange`, `model_json_schema()`).
2. `backend/tests/fixtures/chatbot_mock_tools.py` (and any registry passed to
   `assert_registry_conforms`) for `ok`, `empty`, `not_found`, and `error` paths, including
   `calendar_mode` (`file` vs `business`), unified `alert_rate_pct` (= alert/txn), `in_review`
   status (no `claimed`), D-049 USD estimate metadata (`usd_basis="estimate"`, `fx_sha256`), and
   zero VND/fake-rule regressions.
3. All examples in `chatbot/guardrail_contract.json` and `chatbot/chat_api_contract.json`.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ekyc.contracts.chatbot import (
    ALLOWED_CATEGORIES,
    BLOCKED_CATEGORIES,
    TOOL_DATA_MODELS,
    TOOL_PARAM_MODELS,
    AmlSummaryParams,
    ChatFeedbackRequest,
    ChatFeedbackResponse,
    ChatRequest,
    ChatResponse,
    CurrencyVolumeItem,
    InputGuardrailIn,
    InputGuardrailOut,
    OutputGuardrailOut,
    ToolMeta,
    validate_tool_output,
)
from tests.fixtures.chatbot_mock_tools import MOCK_BUSINESS_DATES, MOCK_TOOL_REGISTRY

REPO_ROOT = Path(__file__).resolve().parents[3]
CHATBOT_DIR = REPO_ROOT / "chatbot"
ToolRegistry = Mapping[str, Callable[..., dict[str, Any]]]

EXPECTED_META_KEYS = set(ToolMeta.model_fields.keys())

CANONICAL_CALLS: dict[str, dict[str, Any]] = {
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


def assert_registry_conforms(
    registry: ToolRegistry,
    *,
    calls: Mapping[str, dict[str, Any]] = CANONICAL_CALLS,
) -> None:
    """Reusable assertion for Person 1's Real Tools and Person 2's Mock Tools."""
    assert set(registry.keys()) == set(TOOL_DATA_MODELS.keys())
    for tool_name, kwargs in calls.items():
        TOOL_PARAM_MODELS[tool_name].model_validate(kwargs)
        result = registry[tool_name](**kwargs)
        assert set(result["meta"].keys()) == EXPECTED_META_KEYS, (
            f"{tool_name}: meta must keep all consistent keys"
        )
        validate_tool_output(tool_name, result, expected_status="ok")
        assert "total_amount_vnd" not in json.dumps(result)
        assert '"claimed"' not in json.dumps(result)


@pytest.fixture(scope="module")
def mock_registry() -> ToolRegistry:
    return MOCK_TOOL_REGISTRY


def test_pydantic_models_emit_json_schemas() -> None:
    assert set(TOOL_PARAM_MODELS.keys()) == set(TOOL_DATA_MODELS.keys())
    assert len(TOOL_DATA_MODELS) == 8
    for name in TOOL_DATA_MODELS:
        p_schema = TOOL_PARAM_MODELS[name].model_json_schema()
        d_schema = TOOL_DATA_MODELS[name].model_json_schema()
        assert p_schema["type"] == "object"
        assert d_schema["type"] == "object"


def test_contract_validation_rules_decimal_dates_and_frozen() -> None:
    with pytest.raises(ValidationError):
        AmlSummaryParams(
            start_date=date(2022, 9, 10),
            end_date=date(2022, 9, 7),
            calendar_mode="file",
        )

    for bad_amount in ("abc", "-100.00", "1,200.50", ""):
        with pytest.raises(ValidationError):
            CurrencyVolumeItem(
                currency="US Dollar",
                transaction_count=1,
                total_amount=bad_amount,
                usd_estimate_fx_v1="100.00",
            )

    params = AmlSummaryParams(
        start_date=date(2022, 9, 8),
        end_date=date(2022, 9, 8),
        calendar_mode="file",
    )
    with pytest.raises(ValidationError):
        params.calendar_mode = "business"


def test_mock_registry_conforms_to_all_pydantic_contracts(
    mock_registry: ToolRegistry,
) -> None:
    assert_registry_conforms(mock_registry)


def test_summary_and_drift_use_unified_alert_rate_and_d049_meta(
    mock_registry: ToolRegistry,
) -> None:
    summary = mock_registry["get_aml_summary"](
        start_date="2022-09-08", end_date="2022-09-08", calendar_mode="file"
    )
    drift = mock_registry["get_aml_drift_and_network_overview"](
        start_date="2022-09-08", end_date="2022-09-08", calendar_mode="file"
    )
    validate_tool_output("get_aml_summary", summary, expected_status="ok")
    validate_tool_output(
        "get_aml_drift_and_network_overview", drift, expected_status="ok"
    )

    # Both tools compute alert_rate_pct = alert_count / txn_count * 100 identically.
    assert (
        summary["data"]["alert_rate_pct"]
        == drift["data"]["drift_days"][0]["alert_rate_pct"]
    )
    assert "flagged_txn_rate_pct" in summary["data"]
    assert summary["meta"]["usd_basis"] == "estimate"
    assert (
        isinstance(summary["meta"]["fx_sha256"], str)
        and len(summary["meta"]["fx_sha256"]) >= 8
    )
    assert set(summary["data"]["review_status_breakdown"].keys()) == {
        "open",
        "in_review",
        "decided",
    }


def test_calendar_mode_business_vs_file_is_respected(
    mock_registry: ToolRegistry,
) -> None:
    # In file mode, 2022-09-08 has data; in business mode (shifted by MOCK_OFFSET_DAYS != 0),
    # 2022-09-08 must return empty while the shifted business date returns ok.
    res_file = mock_registry["get_aml_summary"](
        start_date="2022-09-08", end_date="2022-09-08", calendar_mode="file"
    )
    validate_tool_output("get_aml_summary", res_file, expected_status="ok")

    res_biz_miss = mock_registry["get_aml_summary"](
        start_date="2022-09-08", end_date="2022-09-08", calendar_mode="business"
    )
    validate_tool_output("get_aml_summary", res_biz_miss, expected_status="empty")

    biz_day = MOCK_BUSINESS_DATES[1]
    res_biz_hit = mock_registry["get_aml_summary"](
        start_date=biz_day, end_date=biz_day, calendar_mode="business"
    )
    validate_tool_output("get_aml_summary", res_biz_hit, expected_status="ok")


def test_trends_velocity_rule_has_no_fabricated_txn_count(
    mock_registry: ToolRegistry,
) -> None:
    res = mock_registry["get_aml_trends"](
        start_date="2022-09-07",
        end_date="2022-09-10",
        group_by="velocity_rule",
        calendar_mode="file",
    )
    validate_tool_output("get_aml_trends", res, expected_status="ok")
    assert all(pt["flagged_transaction_count"] is None for pt in res["data"]["series"])


def test_empty_not_found_and_error_edge_cases(mock_registry: ToolRegistry) -> None:
    empty = mock_registry["get_aml_summary"](
        start_date="2099-01-01", end_date="2099-01-02", calendar_mode="file"
    )
    validate_tool_output("get_aml_summary", empty, expected_status="empty")
    assert set(empty["meta"].keys()) == EXPECTED_META_KEYS

    missing_rule = mock_registry["get_aml_rule_detail"](rule_id="UNKNOWN_RULE_999")
    validate_tool_output(
        "get_aml_rule_detail", missing_rule, expected_status="not_found"
    )

    missing_term = mock_registry["lookup_banking_term"](term="quantum_astrology")
    validate_tool_output(
        "lookup_banking_term", missing_term, expected_status="not_found"
    )

    # Enum validation must run before date lookup so bad payment_format always returns error.
    bad_enum = mock_registry["get_aml_summary"](
        start_date="2022-09-08",
        end_date="2022-09-08",
        calendar_mode="business",
        payment_format="INVALID_CHANNEL",
    )
    validate_tool_output("get_aml_summary", bad_enum, expected_status="error")

    inverted = mock_registry["get_aml_summary"](
        start_date="2022-09-10", end_date="2022-09-07", calendar_mode="file"
    )
    validate_tool_output("get_aml_summary", inverted, expected_status="error")


def test_velocity_and_check_error_roles(mock_registry: ToolRegistry) -> None:
    vel = mock_registry["list_aml_rules"](category="velocity")
    validate_tool_output("list_aml_rules", vel, expected_status="ok")
    assert {r["rule_id"] for r in vel["data"]["rules"]} == {
        "RAPID_FAN_OUT",
        "RAPID_FAN_IN",
        "BURST_OUT",
        "PASS_THROUGH",
    }

    chk = mock_registry["get_aml_rule_detail"](rule_id="CHECK_ERROR")
    validate_tool_output("get_aml_rule_detail", chk, expected_status="ok")
    assert chk["data"]["role"] == "system_flag"


def test_json_contract_documents_match_pydantic_models() -> None:
    tools_doc = json.loads(
        (CHATBOT_DIR / "tools_contract.json").read_text(encoding="utf-8")
    )
    doc_tool_names = {
        t["llm_tool_definition"]["function"]["name"] for t in tools_doc["tools"]
    }
    assert doc_tool_names == set(TOOL_DATA_MODELS.keys())
    assert '"claimed"' not in json.dumps(tools_doc)
    assert "total_amount_vnd" not in json.dumps(tools_doc)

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
    assert '"claimed"' not in json.dumps(chat_doc)
    for sample in chat_doc["sample_responses"]:
        ChatRequest.model_validate(sample["request"])
        ChatResponse.model_validate(sample["response"])
    ChatFeedbackRequest.model_validate({"message_id": "m-1", "rating": "up"})
    ChatFeedbackResponse.model_validate({"saved": True, "message_id": "m-1"})
