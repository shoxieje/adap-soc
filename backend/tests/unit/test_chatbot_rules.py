"""The chatbot's AML rule catalog: `list_aml_rules` and `get_aml_rule_detail`, built from the
code (rules, labels, PSI, network, the pinned model's threshold), never from copied numbers."""

import re
import time
from typing import Any

import pytest

from app.aml_network import HUB, TOP_FEATURES
from app.chatbot import rule_texts
from app.chatbot.rule_texts import THRESHOLD_SUMMARY_FEATURE
from app.chatbot.tools_knowledge import (
    GUIDANCE_NOT_APPROVED,
    MODEL_REASON_EXCLUDES,
    get_aml_rule_detail,
    list_aml_rules,
)
from ekyc.contracts.chatbot import CATEGORIES, RuleDetail, RuleSummary, ToolResponse
from ekyc.risk.aml.labels import CODES, LABELS
from ekyc.risk.aml.rules import (
    BURST_OUT_MIN,
    PASS_THROUGH_TENTHS,
    RAPID_FAN_IN_MIN,
    RAPID_FAN_OUT_MIN,
    RULES,
)
from ekyc.risk.drift.psi import DEFAULT_BINS, DRIFT_FEATURES, PSI_FLAG_THRESHOLD
from ekyc.risk.replay.config import load_c1

REASON_CODES = CODES - set(RULES)


def rules_of(category: str) -> list[dict[str, Any]]:
    out = list_aml_rules(category=category)
    assert out["status"] == "ok", out
    rules: list[dict[str, Any]] = out["data"]["rules"]
    assert out["data"]["count"] == len(rules)
    assert out["data"]["category"] == category
    return rules


def ids_of(category: str) -> list[str]:
    return [r["rule_id"] for r in rules_of(category)]


def summary(rule_id: str) -> dict[str, Any]:
    return next(r for r in rules_of("all") if r["rule_id"] == rule_id)


ALL_IDS = [r["rule_id"] for r in list_aml_rules()["data"]["rules"]]


@pytest.fixture
def unapproved(monkeypatch: pytest.MonkeyPatch) -> None:
    """No code has guidance: what a catalog code added before its text is approved sees."""
    monkeypatch.setattr(rule_texts, "REVIEWER_GUIDANCE", {})


def detail(rule_id: object) -> dict[str, Any]:
    return get_aml_rule_detail(rule_id=rule_id)


# ---- list_aml_rules ---------------------------------------------------------------------


def test_velocity_is_the_four_rules_in_rules_order() -> None:
    assert ids_of("velocity") == list(RULES)


def test_model_reason_is_every_reason_code_but_the_velocity_rules() -> None:
    assert MODEL_REASON_EXCLUDES == frozenset(RULES)
    assert set(ids_of("model_reason")) == REASON_CODES
    assert set(ids_of("model_reason")) | set(ids_of("velocity")) == CODES


def test_the_other_categories() -> None:
    assert ids_of("policy") == ["T1", "CHECK_ERROR"]
    assert ids_of("drift") == ["PSI_DRIFT_FLAG"]
    assert ids_of("network") == ["AML_NETWORK_CLUSTER"]


def test_all_is_every_category_once() -> None:
    every = ids_of("all")
    assert len(every) == len(set(every))
    parts = [ids_of(c) for c in CATEGORIES if c != "all"]
    assert every == [i for part in parts for i in part]
    assert (
        set(every)
        == {"T1", "CHECK_ERROR", "PSI_DRIFT_FLAG", "AML_NETWORK_CLUSTER"} | CODES
    )


def test_categories_are_the_contracts() -> None:
    assert CATEGORIES == (
        "all",
        "policy",
        "velocity",
        "drift",
        "network",
        "model_reason",
    )


ROLES = {
    "policy": {"alert_trigger", "error_flag"},  # T1 opens alerts; CHECK_ERROR flags one
    "velocity": {"feature_and_evidence"},
    "drift": {"monitoring_flag"},
    "network": {"network_grouping"},
    "model_reason": {"shap_reason_code"},
}


@pytest.mark.parametrize("category", list(ROLES))
def test_each_category_has_its_role(category: str) -> None:
    rules = rules_of(category)
    assert rules
    assert {r["role"] for r in rules} == ROLES[category]
    assert {r["category"] for r in rules} == {category}


@pytest.mark.parametrize("category", ["velocities", "ALL", "", None])
def test_an_unknown_category_is_an_error_listing_the_valid_ones(
    category: object,
) -> None:
    out = list_aml_rules(category=category)
    assert out["status"] == "error"
    assert out["data"]["valid_values"] == list(CATEGORIES)


def test_list_items_have_exactly_the_contract_fields() -> None:
    for r in rules_of("all"):
        assert RuleSummary.model_validate(r).model_dump() == r


def test_list_output_is_a_valid_wrapper() -> None:
    out = list_aml_rules(category="all")
    ToolResponse.model_validate(out)
    assert set(out) == {"status", "data", "meta"}
    assert out["meta"]["source"]


# ---- threshold_summary ------------------------------------------------------------------


@pytest.mark.parametrize("code", sorted(REASON_CODES))
def test_a_reason_code_has_no_threshold_of_its_own(code: str) -> None:
    assert summary(code)["threshold_summary"] == THRESHOLD_SUMMARY_FEATURE


@pytest.mark.parametrize(
    ("rule_id", "value"),
    [
        ("RAPID_FAN_OUT", RAPID_FAN_OUT_MIN),
        ("RAPID_FAN_IN", RAPID_FAN_IN_MIN),
        ("BURST_OUT", BURST_OUT_MIN),
        ("PSI_DRIFT_FLAG", PSI_FLAG_THRESHOLD),
        ("AML_NETWORK_CLUSTER", HUB),
    ],
)
def test_a_rule_threshold_summary_quotes_its_constant(
    rule_id: str, value: object
) -> None:
    assert str(value) in summary(rule_id)["threshold_summary"]


def test_pass_through_summary_quotes_its_range() -> None:
    low, high = PASS_THROUGH_TENTHS
    text = summary("PASS_THROUGH")["threshold_summary"]
    assert f"{low * 10}%" in text
    assert f"{high * 10}%" in text


def test_t1_summary_quotes_the_pinned_threshold() -> None:
    c1 = load_c1()
    assert c1.threshold is not None
    assert repr(c1.threshold) in summary("T1")["threshold_summary"]


# ---- get_aml_rule_detail ---------------------------------------------------------------


@pytest.mark.usefixtures("unapproved")
@pytest.mark.parametrize("rule_id", ALL_IDS)
def test_a_code_without_approved_guidance_is_an_error(rule_id: str) -> None:
    assert rule_texts.REVIEWER_GUIDANCE.get(rule_id) is None
    out = detail(rule_id)
    assert out["status"] == "error"
    assert out["data"]["error"] == GUIDANCE_NOT_APPROVED
    ToolResponse.model_validate(out)


def test_guidance_not_approved_message() -> None:
    assert GUIDANCE_NOT_APPROVED == "Nội dung hướng dẫn cho mã này chưa được duyệt"


@pytest.mark.parametrize("rule_id", ALL_IDS)
def test_with_guidance_a_code_has_the_contract_detail(rule_id: str) -> None:
    out = detail(rule_id)
    assert out["status"] == "ok", out
    ToolResponse.model_validate(out)
    d = RuleDetail.model_validate(out["data"])
    assert d.model_dump(mode="json") == out["data"]
    assert d.rule_id == rule_id
    assert d.reviewer_guidance == rule_texts.REVIEWER_GUIDANCE[rule_id]
    assert out["data"]["auto_locks_account"] is False
    assert d.references and all(
        r.url.startswith("https://") and r.title for r in d.references
    )
    for key in ("name_vi", "category", "role", "exact_logic", "source_code_ref"):
        assert isinstance(out["data"][key], str) and out["data"][key]
    s = summary(rule_id)
    assert (d.name_vi, d.category, d.role) == (s["name_vi"], s["category"], s["role"])


def test_velocity_details_are_the_code_constants_and_labels() -> None:
    constants: dict[str, dict[str, object]] = {
        "RAPID_FAN_OUT": {"RAPID_FAN_OUT_MIN": RAPID_FAN_OUT_MIN},
        "RAPID_FAN_IN": {"RAPID_FAN_IN_MIN": RAPID_FAN_IN_MIN},
        "BURST_OUT": {"BURST_OUT_MIN": BURST_OUT_MIN},
        "PASS_THROUGH": {"PASS_THROUGH_TENTHS": list(PASS_THROUGH_TENTHS)},
    }
    for rule, expected in constants.items():
        d = detail(rule)["data"]
        for name, value in expected.items():
            assert d["parameters"][name] == value
        assert d["name_vi"] == LABELS[rule].label
        assert d["exact_logic"] == LABELS[rule].description


def test_t1_detail_is_the_pinned_model_and_threshold() -> None:
    c1 = load_c1()
    p = detail("T1")["data"]["parameters"]
    assert p["threshold"] == c1.threshold
    assert p["model_version"] == c1.run


def test_drift_and_network_details_are_the_code_constants() -> None:
    psi = detail("PSI_DRIFT_FLAG")["data"]
    assert psi["parameters"] == {
        "PSI_FLAG_THRESHOLD": PSI_FLAG_THRESHOLD,
        "DRIFT_FEATURES": list(DRIFT_FEATURES),
        "DEFAULT_BINS": DEFAULT_BINS,
    }
    net = detail("AML_NETWORK_CLUSTER")["data"]
    assert net["parameters"] == {"HUB": HUB, "TOP_FEATURES": TOP_FEATURES}
    for d in (psi, net):
        assert "không có trong code" in d["source_code_ref"]


def test_check_error_is_described_as_a_flag_not_a_rule() -> None:
    d = detail("CHECK_ERROR")["data"]
    assert d["role"] == "error_flag"
    assert "flag" in d["exact_logic"]
    assert "không phải luật" in d["exact_logic"]
    assert d["parameters"]["flag"] == "CHECK_ERROR"


@pytest.mark.parametrize("code", sorted(REASON_CODES))
def test_a_reason_code_detail_comes_from_its_labels(code: str) -> None:
    columns = [c for c, lab in LABELS.items() if lab.reason_code == code]
    d = detail(code)["data"]
    assert [f["feature"] for f in d["parameters"]["features"]] == columns
    assert LABELS[columns[0]].description in d["exact_logic"]
    assert d["parameters"]["group"] == LABELS[columns[0]].group


@pytest.mark.parametrize(
    "asked", ["pass_through", "  PASS_THROUGH  ", "Pass_Through\n"]
)
def test_a_code_is_found_ignoring_case_and_spaces(asked: str) -> None:
    out = detail(asked)
    assert out["status"] == "ok"
    assert out["data"]["rule_id"] == "PASS_THROUGH"


@pytest.mark.parametrize("asked", ["NON_EXISTENT_RULE_999", "AML_R01", "PASS THROUGH"])
def test_an_unknown_code_is_not_found_with_the_valid_codes(asked: str) -> None:
    out = detail(asked)
    assert out["status"] == "not_found"
    assert out["data"]["valid_values"] == ALL_IDS
    ToolResponse.model_validate(out)


@pytest.mark.parametrize("asked", ["", "   ", None, 12])
def test_an_empty_code_is_an_error(asked: object) -> None:
    out = detail(asked)
    assert out["status"] == "error"
    assert "rule_id" in out["data"]["error"]


def test_a_code_left_out_of_the_guidance_is_an_error_and_the_others_still_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    partial = {
        k: v for k, v in rule_texts.REVIEWER_GUIDANCE.items() if k != "SHORT_CYCLE"
    }
    monkeypatch.setattr(rule_texts, "REVIEWER_GUIDANCE", partial)
    assert detail("SHORT_CYCLE")["data"]["error"] == GUIDANCE_NOT_APPROVED
    assert detail("T1")["status"] == "ok"


# ---- the draft guidance (v1, pending review) -------------------------------------------


def test_guidance_covers_exactly_the_catalog_codes() -> None:
    assert set(rule_texts.REVIEWER_GUIDANCE) == set(ALL_IDS)
    assert len(rule_texts.REVIEWER_GUIDANCE) == len(ALL_IDS)


@pytest.mark.parametrize("rule_id", ALL_IDS)
def test_guidance_is_text(rule_id: str) -> None:
    text = rule_texts.REVIEWER_GUIDANCE[rule_id]
    assert isinstance(text, str) and text.strip()


@pytest.mark.parametrize("code", sorted(REASON_CODES))
def test_reason_code_guidance_does_not_say_which_way_it_moved_the_score(
    code: str,
) -> None:
    # a reason can raise or lower the score (`reasons()`'s `direction`): the text stays neutral
    text = rule_texts.REVIEWER_GUIDANCE[code].casefold()
    for word in ("đẩy", "tăng", "giảm"):
        assert word not in text, (code, word)


@pytest.mark.parametrize("rule_id", ALL_IDS)
def test_guidance_has_no_number(rule_id: str) -> None:
    # thresholds are in `parameters`, read from the code: a typed number would go stale
    assert re.search(r"\d", rule_texts.REVIEWER_GUIDANCE[rule_id]) is None


def test_the_catalog_answers_fast() -> None:
    started = time.perf_counter()
    list_aml_rules(category="all")
    detail("T1")
    detail("NOPE")
    assert time.perf_counter() - started < 0.5
