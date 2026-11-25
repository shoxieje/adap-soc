"""The reasons behind a #12 score: merged by code, ordered by SHAP, rules first, money hidden.

Synthetic data only: terms written by hand for the rules of the function, and a small model
trained on noise for the sample alert (these tests check structure, not how well it scores).
"""

import re
from pathlib import Path

import pytest

from ekyc.agent.investigator.wording import BANNED
from ekyc.contracts.alert import (
    AlertExplanation,
    FeatureContribution,
    TransactionExplanation,
)
from ekyc.risk.aml.labels import CODES, EFFECT_RULE_NO_SHAP, HIDDEN, LABELS
from ekyc.risk.aml.model import MODEL_INPUTS
from ekyc.risk.aml.reasons import UnknownFeature, reasons
from ekyc.risk.replay.window import score_window
from tests.unit.test_aml_replay_window import FX, _frame, _model


def term(feature: str, value: float | None, shap: float) -> FeatureContribution:
    return FeatureContribution(feature=feature, value=value, shap=shap)


def txn(*terms: FeatureContribution, tid: str = "1") -> TransactionExplanation:
    return TransactionExplanation(
        transaction_id=tid, score=0.9, contributions=list(terms)
    )


def test_the_columns_of_one_code_become_one_reason_with_their_shap_added() -> None:
    out = reasons(
        txn(
            term("from_n_currencies", 5.0, 2.0),
            term("payment_format_ach", 1.0, 4.0),
            term("to_n_currencies", 3.0, 0.5),
        )
    )

    by_code = {r.reason_code: r for r in out}
    cur = by_code["MULTI_CURRENCY"]
    assert cur.shap == 2.5
    assert cur.features == ("from_n_currencies", "to_n_currencies")
    # the label, value and sentence are the largest term's: the sending account's
    assert (cur.label, cur.value) == (LABELS["from_n_currencies"].label, "5")
    assert LABELS["from_n_currencies"].description in cur.text
    assert len(out) == 2
    assert "Đã gộp 2 yếu tố cùng loại" in cur.text
    assert "Đã gộp" not in by_code["PAYMENT_FORMAT"].text  # nothing merged


def test_reasons_are_ordered_by_the_size_of_the_merged_shap() -> None:
    out = reasons(
        txn(
            term("payment_format_ach", 1.0, 3.0),  # alone the largest term...
            term("from_n_currencies", 5.0, 2.0),
            term("to_n_currencies", 3.0, 2.0),  # ...but these two merge to 4.0
            term("from_fan_out", 2.0, -1.0),
        )
    )

    assert [r.reason_code for r in out] == [
        "MULTI_CURRENCY",
        "PAYMENT_FORMAT",
        "FAN_OUT_COUNTERPARTIES",
    ]
    sizes = [abs(r.shap or 0) for r in out]
    assert sizes == sorted(sizes, reverse=True)


def test_k_keeps_the_largest_reasons_and_never_a_rule_out() -> None:
    terms = [
        term("payment_format_ach", 1.0, 5.0),
        term("from_n_currencies", 5.0, 4.0),
        term("from_fan_out", 2.0, 3.0),
        term("to_fan_in", 2.0, 2.0),
    ]

    out = reasons(txn(*terms), velocity_rule_hits=["BURST_OUT"], k=2)

    assert [r.reason_code for r in out] == [
        "BURST_OUT",
        "PAYMENT_FORMAT",
        "MULTI_CURRENCY",
    ]


def test_a_rule_the_alert_hit_comes_first_even_with_no_shap_term() -> None:
    out = reasons(
        txn(term("payment_format_ach", 1.0, 9.0)),
        velocity_rule_hits=["PASS_THROUGH", "RAPID_FAN_OUT"],
    )

    rules = out[:2]
    assert [r.reason_code for r in rules] == [
        "RAPID_FAN_OUT",
        "PASS_THROUGH",
    ]  # RULES order
    assert all(r.is_rule and r.shap is None and r.value == "kích hoạt" for r in rules)
    assert all(r.direction == "increase" for r in rules)
    assert out[2].reason_code == "PAYMENT_FORMAT" and not out[2].is_rule


def test_a_rule_with_a_shap_term_is_one_reason_first_in_the_list() -> None:
    out = reasons(
        txn(
            term("payment_format_ach", 1.0, 9.0),
            term("RAPID_FAN_OUT", 1.0, 0.25),
        ),
        velocity_rule_hits=["RAPID_FAN_OUT"],
    )

    assert [r.reason_code for r in out] == ["RAPID_FAN_OUT", "PAYMENT_FORMAT"]
    assert (out[0].shap, out[0].value, out[0].is_rule) == (0.25, "kích hoạt", True)
    assert sum(r.reason_code == "RAPID_FAN_OUT" for r in out) == 1


def test_a_rule_the_alert_did_not_hit_is_an_ordinary_reason() -> None:
    out = reasons(
        txn(term("BURST_OUT", 0.0, -0.5), term("payment_format_ach", 1.0, 2.0))
    )

    assert [r.reason_code for r in out] == ["PAYMENT_FORMAT", "BURST_OUT"]
    assert (out[1].value, out[1].direction) == ("không", "decrease")


def test_a_positive_shap_raises_the_risk_and_a_negative_one_lowers_it() -> None:
    up, down = reasons(
        txn(term("from_n_currencies", 5.0, 1.5), term("from_fan_out", 1.0, -1.0))
    )

    assert (up.direction, down.direction) == ("increase", "decrease")
    assert up.text.endswith("làm tăng điểm rủi ro.")
    assert down.text.endswith("làm giảm điểm rủi ro.")
    assert up.shap == 1.5 and down.shap == -1.0


def test_an_amount_is_never_printed_even_if_a_value_arrives() -> None:
    out = reasons(
        txn(
            term("amount_usd_equiv", None, 1.0),
            term("from_out_amount_sum_usd_equiv", 1234567.89, 0.5),
        )
    )

    assert [r.value for r in out] == [HIDDEN, HIDDEN]
    for r in out:
        assert not re.search(r"\d", r.text + r.label + r.value)
        assert "công cụ tài chính" in r.text


def test_values_are_formatted_for_a_reader() -> None:
    out = {
        r.reason_code: r.value
        for r in reasons(
            txn(
                term("from_n_currencies", 5.0, 5.0),
                term("from_cross_currency_share", 0.5, 4.0),
                term("payment_format_ach", 1.0, 3.0),
                term("payment_format_wire", 0.0, 0.01),
                term("from_fan_out", 2.5, 2.0),
            )
        )
    }

    assert out["MULTI_CURRENCY"] == "5"
    assert out["CROSS_CURRENCY"] == "50%"
    assert out["PAYMENT_FORMAT"] == "có"
    assert out["FAN_OUT_COUNTERPARTIES"] == "2,5"


def test_a_term_of_zero_is_left_out() -> None:
    out = reasons(txn(term("from_fan_out", 2.0, 0.0), term("from_fan_in", 1.0, 0.5)))

    assert [r.reason_code for r in out] == ["FAN_IN_COUNTERPARTIES"]


def test_a_merged_group_whose_shap_cancels_to_zero_is_dropped() -> None:
    out = reasons(
        txn(
            term("from_n_currencies", 5.0, 0.5),
            term("to_n_currencies", 1.0, -0.5),
            term("from_out_degree", 3.0, 0.25),
            term("to_in_degree", 2.0, -0.25 + 5e-7),
            term("payment_format_ach", 1.0, 1.0),
        )
    )

    assert [r.reason_code for r in out] == ["PAYMENT_FORMAT"]


def test_a_merged_group_picks_main_matching_the_groups_direction() -> None:
    up = reasons(
        txn(
            term("from_out_degree", 10.0, -0.8),
            term("to_in_degree", 5.0, 0.5),
            term("from_n_txns", 20.0, 0.4),
        )
    )
    assert len(up) == 1
    assert (up[0].direction, up[0].shap) == ("increase", 0.1)
    assert (up[0].label, up[0].value) == (LABELS["to_in_degree"].label, "5")
    assert LABELS["to_in_degree"].description in up[0].text

    down = reasons(
        txn(
            term("from_out_degree", 10.0, 0.8),
            term("to_in_degree", 5.0, -0.5),
            term("from_n_txns", 20.0, -0.4),
        )
    )
    assert len(down) == 1
    assert (down[0].direction, down[0].shap) == ("decrease", -0.1)
    assert (down[0].label, down[0].value) == (LABELS["to_in_degree"].label, "5")
    assert LABELS["to_in_degree"].description in down[0].text


def test_a_rule_hit_on_another_transaction_uses_the_rule_only_reason() -> None:
    out = reasons(
        txn(
            term("BURST_OUT", 0.0, -0.3),
            term("payment_format_ach", 1.0, 2.0),
        ),
        velocity_rule_hits=["BURST_OUT"],
    )

    assert [r.reason_code for r in out] == ["BURST_OUT", "PAYMENT_FORMAT"]
    rule = out[0]
    assert (rule.is_rule, rule.value, rule.direction, rule.shap) == (
        True,
        "kích hoạt",
        "increase",
        None,
    )
    assert EFFECT_RULE_NO_SHAP in rule.text


def test_a_column_with_no_label_is_an_error_not_a_gap() -> None:
    with pytest.raises(UnknownFeature, match="graph_cycle_3"):
        reasons(txn(term("graph_cycle_3", 1.0, 0.7)))
    with pytest.raises(UnknownFeature, match="labels.py"):
        reasons(txn(term("from_fan_out", 2.0, 1.0), term("graph_cycle_3", 1.0, 0.0)))


def test_an_unknown_rule_is_an_error() -> None:
    with pytest.raises(UnknownFeature, match="not a velocity rule"):
        reasons(txn(term("from_fan_out", 2.0, 1.0)), velocity_rule_hits=["NOT_A_RULE"])


def test_a_value_is_required_unless_it_is_an_amount() -> None:
    with pytest.raises(UnknownFeature, match="no value"):
        reasons(txn(term("from_fan_out", None, 1.0)))


def test_an_alert_explanation_is_read_through_its_highest_scoring_transaction() -> None:
    first = txn(term("payment_format_ach", 1.0, 3.0), tid="7")
    second = txn(term("from_fan_out", 2.0, 9.0), tid="8")
    explanation = AlertExplanation(model_version="aml-1/r02", items=[first, second])
    before = explanation.model_dump()

    out = reasons(explanation)

    assert [r.reason_code for r in out] == ["PAYMENT_FORMAT"]
    assert explanation.model_dump() == before  # read-only

    only_rules = AlertExplanation(model_version="aml-1/r02", items=[])
    assert [
        r.reason_code for r in reasons(only_rules, velocity_rule_hits=["BURST_OUT"])
    ] == ["BURST_OUT"]


def test_the_sample_alert_with_the_highest_score(tmp_path: Path) -> None:
    """A whole alert, rebuilt from synthetic data: the replay's own explanation in, reasons out."""
    model, _ = _model(tmp_path, hot=True)
    frame = _frame()
    first_day = frame["at"].dt.floor("D") == frame["at"].dt.floor("D").min()
    day = frame[first_day]
    candidates = score_window(model, day, FX, is_flagged=lambda score: score >= 0.58)
    assert candidates
    top = max(candidates, key=lambda c: c.score)

    out = reasons(top.explanation, velocity_rule_hits=top.velocity_rule_hits)

    assert 0 < len(out) <= len(top.velocity_rule_hits) + 5
    assert [r.reason_code for r in out[: len(top.velocity_rule_hits)]] == list(
        top.velocity_rule_hits
    )
    for r in out:
        assert r.reason_code in CODES and set(r.features) <= set(MODEL_INPUTS)
        assert r.text.endswith(".") and r.label and r.value
        assert not any(w in r.text.lower() for w in BANNED)
        if any(f.endswith("_usd_equiv") for f in r.features):
            assert r.value == HIDDEN
    rest = [abs(r.shap or 0) for r in out if not r.is_rule]
    assert rest == sorted(rest, reverse=True)
