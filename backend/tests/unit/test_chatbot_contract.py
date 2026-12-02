"""The chatbot's tool contract as shared models (`ekyc.contracts.chatbot`): what every tool
takes and answers, with the decisions the chatbot lead fixed on top of the JSON contract."""

import ast
import inspect
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import BaseModel

from app.chatbot import rule_texts
from app.chatbot.tools_analytics import (
    get_aml_drift_and_network_overview,
    get_aml_summary,
    get_aml_trends,
    get_channel_and_currency_breakdown,
    get_top_flagged_rules,
)
from app.chatbot.tools_knowledge import (
    get_aml_rule_detail,
    glossary,
    list_aml_rules,
    lookup_banking_term,
)
from app.chatbot.tools_legal import (
    get_legal_article,
    get_legal_outline,
    list_legal_documents,
    search_legal_articles,
)
from ekyc.contracts import chatbot as c
from ekyc.contracts.case import CaseStatus
from ekyc.risk.aml.features import PAYMENT_FORMATS
from ekyc.risk.aml.rules import RULES

TOOLS = (
    "get_aml_summary",
    "get_aml_trends",
    "get_top_flagged_rules",
    "get_channel_and_currency_breakdown",
    "get_aml_drift_and_network_overview",
    "list_aml_rules",
    "get_aml_rule_detail",
    "lookup_banking_term",
    "get_legal_outline",
    "get_legal_article",
    "search_legal_articles",
    "list_legal_documents",
)
ANALYTICS = TOOLS[:5]


def _models(root: type[BaseModel]) -> list[type[BaseModel]]:
    """`root` and every model nested in its fields."""
    seen: list[type[BaseModel]] = []

    def visit(tp: Any) -> None:
        if isinstance(tp, type) and issubclass(tp, BaseModel):
            if tp in seen:
                return
            seen.append(tp)
            for field in tp.model_fields.values():
                visit(field.annotation)
        for arg in get_args(tp):
            visit(arg)

    visit(root)
    return seen


# ---- the module ------------------------------------------------------------------------


def test_the_contract_imports_only_the_standard_library_and_pydantic() -> None:
    source = Path(c.__file__).read_text(encoding="utf-8")
    top: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            top.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, "no relative import"
            top.add((node.module or "").split(".")[0])
    assert top <= set(sys.stdlib_module_names) | {"pydantic", "__future__"}, top


def test_the_contract_has_every_tool() -> None:
    assert tuple(c.TOOL_MODELS) == TOOLS


def _schemas() -> dict[str, dict[str, Any]]:
    return {
        name: {"params": params.model_json_schema(), "data": data.model_json_schema()}
        for name, (params, data) in c.TOOL_MODELS.items()
    }


def test_every_tool_has_a_params_and_a_data_schema() -> None:
    schemas = _schemas()
    assert tuple(schemas) == TOOLS
    for name, pair in schemas.items():
        assert pair["params"]["type"] == "object", name
        assert "properties" in pair["params"], name  # empty for a tool with no argument
        assert pair["data"]["type"] == "object" and pair["data"]["properties"], name
        params_model, _ = c.TOOL_MODELS[name]
        assert params_model.__doc__ and len(params_model.__doc__.strip()) >= 30, name
    json.dumps(schemas)  # plain JSON


def test_the_params_refuse_an_unknown_argument() -> None:
    for name in TOOLS:
        assert _schemas()[name]["params"]["additionalProperties"] is False


# ---- decision 1: review status ---------------------------------------------------------


def test_review_status_is_the_case_lifecycle() -> None:
    assert (
        get_args(c.ReviewStatus)
        == get_args(CaseStatus)
        == (
            "open",
            "in_review",
            "decided",
        )
    )
    assert c.REVIEW_STATUSES == get_args(c.ReviewStatus)


def test_no_schema_says_claimed() -> None:
    assert "claimed" not in json.dumps(_schemas())


def test_the_summary_breaks_down_by_the_case_statuses() -> None:
    assert tuple(c.ReviewStatusBreakdown.model_fields) == c.REVIEW_STATUSES
    filters = get_args(c.SummaryParams.model_fields["review_status"].annotation)
    assert filters == ("all", *c.REVIEW_STATUSES)


# ---- decision 2: the rates -------------------------------------------------------------


@pytest.mark.parametrize(
    ("part", "whole", "expected"),
    [
        (5, 1000, 0.5),
        (1, 3, 33.3333),
        (1598, 482751, 0.331),
        (0, 10, 0.0),
        (7, 7, 100.0),
    ],
)
def test_a_rate_is_a_rounded_percentage(part: int, whole: int, expected: float) -> None:
    assert c.alert_rate_pct(part, whole) == expected
    assert c.flagged_txn_rate_pct(part, whole) == expected
    assert c.alert_rate_pct(part, whole) == round(part / whole * 100, c.RATE_DECIMALS)


def test_alert_rate_agrees_with_the_drift_report() -> None:
    alerts, txns = 1598, 482751
    drift_alert_rate = alerts / txns  # how `app/replay.py` stores `alert_rate`
    assert c.alert_rate_pct(alerts, txns) == round(
        drift_alert_rate * 100, c.RATE_DECIMALS
    )


@pytest.mark.parametrize("part", [0, 3])
def test_a_rate_over_no_transaction_is_zero(part: int) -> None:
    # the contract types the rate as a number, never null, and its mock answers 0.0
    assert c.alert_rate_pct(part, 0) == 0.0
    assert c.flagged_txn_rate_pct(part, 0) == 0.0


def test_the_rates_are_in_summary_and_trends_with_their_formula() -> None:
    for model in (c.SummaryData, c.DayTrendPoint):
        for name in ("alert_rate_pct", "flagged_txn_rate_pct"):
            description = model.model_fields[name].description or ""
            assert "× 100" in description, (model, name)


# ---- decisions 3, 4, 5: money and the fields with no source -----------------------------


def test_every_us_dollar_field_is_named_an_estimate() -> None:
    # the money in every tool's data; `meta.usd_basis` labels it and is no amount
    data_models = [m for _, data in c.TOOL_MODELS.values() for m in _models(data)]
    for model in data_models:
        for name in model.model_fields:
            if "usd" in name:
                assert name.endswith("usd_estimate_fx_v1"), (model.__name__, name)


def test_meta_says_the_us_dollar_basis_and_the_table() -> None:
    meta = c.ToolMeta(source="x", usd_basis="estimate", fx_sha256="ab" * 32)
    assert (meta.usd_basis, meta.fx_sha256) == ("estimate", "ab" * 32)
    assert get_args(c.ToolMeta.model_fields["usd_basis"].annotation) == (
        c.UsdBasis,
        type(None),
    )
    assert get_args(c.UsdBasis) == ("estimate",)


def test_a_currency_row_has_its_exact_amount_beside_the_estimate() -> None:
    for model in (c.CurrencyVolume, c.CurrencyBreakdown):
        names = set(model.model_fields)
        assert any(n.endswith("usd_estimate_fx_v1") for n in names), model
        assert any("amount" in n and "usd" not in n for n in names), model


def test_no_analytics_model_keeps_a_field_with_no_source() -> None:
    rule_fields = c.RuleTrendPoint.model_fields
    assert "flagged_transaction_count" not in rule_fields
    assert not [n for n in rule_fields if "volume" in n]
    for model in (c.GroupTrendPoint, c.FormatBreakdown):
        assert "alert_count" not in model.model_fields, model
        assert "alerts_touching_count" in model.model_fields, model
        description = model.model_fields["alerts_touching_count"].description or ""
        assert "chồng lấn" in description


@pytest.mark.parametrize("tool", ANALYTICS)
def test_no_analytics_schema_keeps_an_old_us_dollar_name(tool: str) -> None:
    schema = json.dumps(_schemas()[tool])
    for old in (
        "flagged_volume_usd_fx_v1",
        "total_amount_usd_fx_v1",
        '"usd_estimate_fx_v1"',
        "share_of_usd_volume_pct",
        "volume_usd_delta_pct",
    ):
        assert old not in schema, (tool, old)


def test_money_fields_name_the_paying_leg_of_bank_transaction() -> None:
    for model, name in (
        (c.CurrencyVolume, "total_amount"),
        (c.CurrencyBreakdown, "total_amount_paid_exact"),
    ):
        description = model.model_fields[name].description or ""
        assert "bank_transaction" in description and "amount_paid" in description
        assert "alert.transactions" in description  # named as what it is not


# ---- decisions 6, 7 ---------------------------------------------------------------------


def test_unique_accounts_are_distinct_over_the_whole_range() -> None:
    description = (
        c.SummaryData.model_fields["unique_flagged_accounts"].description or ""
    )
    assert "distinct" in description and "cả khoảng" in description


def test_the_network_says_it_is_not_filtered_by_date() -> None:
    field = c.DriftNetworkData.model_fields["open_network_summary"]
    assert "không lọc theo ngày" in (field.description or "").casefold()
    assert "total_amount_usd_estimate_fx_v1" in c.ClusterSummary.model_fields


# ---- decision 8: meta keeps every key --------------------------------------------------


def test_meta_writes_every_key_even_when_null() -> None:
    out = c.ToolResponse(status="ok", meta=c.ToolMeta(source="x")).as_dict()
    assert set(out["meta"]) == set(c.ToolMeta.model_fields)
    assert out["meta"]["run_id"] is None
    assert out["meta"]["usd_basis"] is None


# ---- decision 10: the error flag role --------------------------------------------------


def test_the_role_enum_has_an_error_flag() -> None:
    assert "error_flag" in get_args(c.Role)


def test_check_error_is_an_error_flag() -> None:
    item = next(
        r
        for r in list_aml_rules("policy")["data"]["rules"]
        if r["rule_id"] == "CHECK_ERROR"
    )
    assert item["role"] == "error_flag"


# ---- the code's lists ------------------------------------------------------------------


def test_the_fixed_lists_match_the_code() -> None:
    assert get_args(c.VelocityRule) == tuple(RULES)
    assert get_args(c.PaymentFormat) == tuple(PAYMENT_FORMATS)
    assert c.CATEGORIES == ("all", *get_args(c.Category))


# ---- the knowledge tools' real answers -------------------------------------------------


def test_list_aml_rules_answers_the_contract() -> None:
    out = list_aml_rules(category="all")
    c.ToolResponse.model_validate(out)
    c.ListRulesData.model_validate(out["data"])


@pytest.mark.parametrize("rule_id", sorted(rule_texts.REVIEWER_GUIDANCE))
def test_get_aml_rule_detail_answers_the_contract(rule_id: str) -> None:
    out = get_aml_rule_detail(rule_id=rule_id)
    assert out["status"] == "ok"
    c.ToolResponse.model_validate(out)
    c.RuleDetail.model_validate(out["data"])


@pytest.mark.parametrize("term_id", [t.term_id for t in glossary()])
def test_lookup_banking_term_answers_the_contract(term_id: str) -> None:
    term = next(t for t in glossary() if t.term_id == term_id)
    out = lookup_banking_term(term=term.term_vi)
    c.ToolResponse.model_validate(out)
    c.GlossaryEntry.model_validate(out["data"])


# ---- strict models (the Lead's review of #104) -----------------------------------------


def _module_models() -> list[type[BaseModel]]:
    return [
        obj
        for _, obj in inspect.getmembers(c, inspect.isclass)
        if issubclass(obj, BaseModel) and obj.__module__ == c.__name__
    ]


def test_no_model_takes_an_unknown_field() -> None:
    models = _module_models()
    assert c.ToolMeta in models and c.LegalRefOut in models and c.RefusalData in models
    for model in models:
        assert model.model_config.get("extra") == "forbid", model.__name__


def _objects(schema: Any) -> list[dict[str, Any]]:
    """Every object of a JSON Schema that lists properties, nested `$defs` included."""
    found: list[dict[str, Any]] = []
    if isinstance(schema, dict):
        if "properties" in schema:
            found.append(schema)
        for value in schema.values():
            found += _objects(value)
    elif isinstance(schema, list):
        for value in schema:
            found += _objects(value)
    return found


def test_every_schema_object_refuses_an_unknown_field() -> None:
    schemas = [
        _schemas(),
        c.ToolResponse.model_json_schema(),
        c.RefusalData.model_json_schema(),
    ]
    objects = _objects(schemas)
    assert objects
    for obj in objects:
        assert obj.get("additionalProperties") is False, sorted(obj["properties"])


@pytest.mark.parametrize("model", [c.RuleSummary, c.RuleDetail])
def test_auto_locks_account_is_required_and_always_false(
    model: type[BaseModel],
) -> None:
    field = model.model_fields["auto_locks_account"]
    assert field.is_required()
    assert get_args(field.annotation) == (False,)
    assert "auto_locks_account" in model.model_json_schema()["required"]


def test_every_rule_in_the_list_says_it_locks_nothing() -> None:
    for item in list_aml_rules()["data"]["rules"]:
        assert item["auto_locks_account"] is False


# ---- the params match the tools -------------------------------------------------------

BUILT: dict[str, Callable[..., dict[str, Any]]] = {
    "get_aml_summary": get_aml_summary,
    "get_aml_trends": get_aml_trends,
    "get_channel_and_currency_breakdown": get_channel_and_currency_breakdown,
    "get_top_flagged_rules": get_top_flagged_rules,
    "get_aml_drift_and_network_overview": get_aml_drift_and_network_overview,
    "list_aml_rules": list_aml_rules,
    "get_aml_rule_detail": get_aml_rule_detail,
    "lookup_banking_term": lookup_banking_term,
    "get_legal_outline": get_legal_outline,
    "get_legal_article": get_legal_article,
    "search_legal_articles": search_legal_articles,
    "list_legal_documents": list_legal_documents,
}


@pytest.mark.parametrize("name", sorted(BUILT))
def test_a_tools_arguments_are_its_params_model(name: str) -> None:
    """A 2A tool also takes the `session` it reads with: the caller's, not the model's."""
    params = set(inspect.signature(BUILT[name]).parameters) - {"session"}
    assert params == set(c.TOOL_MODELS[name][0].model_fields), name


@pytest.mark.parametrize("name", sorted(BUILT))
def test_a_tools_defaults_are_its_params_models(name: str) -> None:
    model = c.TOOL_MODELS[name][0]
    for param in inspect.signature(BUILT[name]).parameters.values():
        if param.name == "session":
            continue
        field = model.model_fields[param.name]
        if field.is_required():
            assert param.default is inspect.Parameter.empty, (name, param.name)
        else:
            assert param.default == field.default, (name, param.name)


@pytest.mark.parametrize(
    ("name", "kwargs"),
    [
        ("list_aml_rules", {"category": 5}),
        ("list_aml_rules", {"category": ""}),
        ("list_aml_rules", {"category": None}),
        ("get_aml_rule_detail", {"rule_id": 5}),
        ("get_aml_rule_detail", {"rule_id": ""}),
        ("get_aml_rule_detail", {"rule_id": ["T1"]}),
        ("lookup_banking_term", {"term": None}),
        ("lookup_banking_term", {"term": "  "}),
        ("lookup_banking_term", {"term": ["STR"]}),
    ],
)
def test_a_bad_call_answers_the_error_wrapper(
    name: str, kwargs: dict[str, Any]
) -> None:
    out = BUILT[name](**kwargs)
    assert out["status"] == "error"
    c.ToolResponse.model_validate(out)
    c.RefusalData.model_validate(out["data"])


def test_a_not_found_answers_the_refusal_model() -> None:
    for out in (get_aml_rule_detail(rule_id="NOPE"), lookup_banking_term(term="money")):
        assert out["status"] == "not_found"
        c.RefusalData.model_validate(out["data"])
