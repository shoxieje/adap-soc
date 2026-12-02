"""`ekyc.contracts.chatbot_api` against the tools: the fake 2A tools (`tests.chatbot_fakes`)
and the real 2B tools all pass `validate_tool_output` against `TOOL_MODELS`. The tool models
themselves are `test_chatbot_contract.py`'s."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    list_aml_rules,
    lookup_banking_term,
)
from ekyc.contracts.chatbot import TOOL_MODELS
from ekyc.contracts.chatbot_api import validate_tool_output
from tests.chatbot_fakes import FAKE_TOOL_REGISTRY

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
    "get_legal_outline": {"doc_id": "LPCRT_2022"},
    "get_legal_article": {"ref": "LPCRT_2022/D28"},
    "search_legal_articles": {"query": "chia nhỏ"},
    "list_legal_documents": {},
}


def test_every_tool_conforms_to_the_contract() -> None:
    wired: dict[str, Callable[..., dict[str, Any]]] = {
        **FAKE_TOOL_REGISTRY,
        "list_aml_rules": list_aml_rules,
        "get_aml_rule_detail": get_aml_rule_detail,
        "lookup_banking_term": lookup_banking_term,
    }
    assert set(wired) == set(_CANONICAL_CALLS) == set(TOOL_MODELS)
    for name, kwargs in _CANONICAL_CALLS.items():
        param_model, _ = TOOL_MODELS[name]
        param_model.model_validate(kwargs)
        validate_tool_output(name, wired[name](**kwargs), expected_status="ok")
        validate_tool_output(
            name, FAKE_TOOL_REGISTRY[name](**kwargs), expected_status="ok"
        )


def test_trends_all_group_by_modes_conform_to_the_contract() -> None:
    for group_by in ("day", "velocity_rule", "payment_format", "currency"):
        res = FAKE_TOOL_REGISTRY["get_aml_trends"](
            start_date="2022-09-07",
            end_date="2022-09-10",
            group_by=group_by,
            calendar_mode="file",
        )
        validate_tool_output("get_aml_trends", res, expected_status="ok")
