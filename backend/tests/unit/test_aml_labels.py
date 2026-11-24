"""The #12 feature labels: every model input is named, in words a reviewer can read.

When a column joins `MODEL_INPUTS` or the graph features, `test_every_model_input_has_a_label`
names it: add its entry to `ekyc/risk/aml/labels.py`.
"""

import re
from typing import get_args

from ekyc.contracts.decision import Flag
from ekyc.risk.aml.labels import (
    CODES,
    EFFECT,
    EFFECT_RULE_NO_SHAP,
    LABELS,
    MERGED,
    MONEY_COLUMNS,
)
from ekyc.risk.aml.model import GRAPH_MODEL_INPUTS, MODEL_INPUTS, MONEY_SUFFIX
from ekyc.risk.aml.rules import (
    BURST_OUT_MIN,
    PASS_THROUGH_TENTHS,
    RAPID_FAN_IN_MIN,
    RAPID_FAN_OUT_MIN,
    RULES,
)

CODE = re.compile(r"^[A-Z][A-Z0-9]*(_[A-Z0-9]+)*$")
# A score is not a finding: no verdict, and no cause (SHAP says how the model scored, not why)
VERDICT_WORDS = (
    "rửa tiền",
    "phạm tội",
    "tội phạm",
    "gian lận",
    "lừa đảo",
    "đáng ngờ",
    "bất hợp pháp",
    "money laundering",
    "laundering",
    "fraud",
    "criminal",
    "guilty",
)
CAUSAL_WORDS = (
    "gây ra",
    "dẫn đến",
    "khiến",
    "vì vậy",
    "do đó",
    "bởi vì",
    "nguyên nhân",
)
BANNED = VERDICT_WORDS + CAUSAL_WORDS


def all_words() -> list[str]:
    words = [EFFECT_RULE_NO_SHAP, MERGED, *EFFECT.values()]
    for label in LABELS.values():
        words += [label.label, label.description]
    return words


def test_every_model_input_has_a_label_and_the_table_has_no_extra() -> None:
    assert set(LABELS) == set(GRAPH_MODEL_INPUTS)
    assert len(LABELS) == len(GRAPH_MODEL_INPUTS) == 51
    assert set(MODEL_INPUTS) < set(LABELS) and len(MODEL_INPUTS) == 42


def test_reason_codes_are_fixed_upper_case_ids() -> None:
    for name, label in LABELS.items():
        assert CODE.match(label.reason_code), name


def test_a_reason_code_belongs_to_one_group_and_one_unit() -> None:
    groups: dict[str, set[str]] = {}
    units: dict[str, set[str]] = {}
    for label in LABELS.values():
        groups.setdefault(label.reason_code, set()).add(label.group)
        units.setdefault(label.reason_code, set()).add(label.unit)
    assert all(len(g) == 1 for g in groups.values()), groups
    assert all(len(u) == 1 for u in units.values()), units
    assert CODES == set(groups)


def test_codes_do_not_repeat_a_name_the_system_already_uses() -> None:
    taken = set(get_args(Flag)) | {
        "MODEL_MISSING",
        "MODEL_UNREADABLE",
        "MODEL_HASH_MISMATCH",
        "CHECK_ERROR",
    }
    assert not (CODES & taken), CODES & taken


def test_the_velocity_rules_keep_their_own_names_as_codes() -> None:
    velocity = {n: lab for n, lab in LABELS.items() if lab.group == "velocity"}
    assert set(velocity) == set(RULES)  # velocity_rule_hits names them already
    assert all(lab.reason_code == name for name, lab in velocity.items())
    assert all(lab.unit == "flag" for lab in velocity.values())


def test_a_rule_sentence_reads_its_minimums_from_the_rules() -> None:
    d = {rule: LABELS[rule].description for rule in RULES}
    assert str(RAPID_FAN_OUT_MIN) in d["RAPID_FAN_OUT"]
    assert str(RAPID_FAN_IN_MIN) in d["RAPID_FAN_IN"]
    assert str(BURST_OUT_MIN) in d["BURST_OUT"]
    low, high = (t * 10 for t in PASS_THROUGH_TENTHS)
    assert f"{low}%" in d["PASS_THROUGH"] and f"{high}%" in d["PASS_THROUGH"]


def test_an_amount_column_is_money_and_its_words_hold_no_number() -> None:
    money = {n for n, lab in LABELS.items() if lab.unit == "money"}
    assert (
        money
        == {c for c in MODEL_INPUTS if c.endswith(MONEY_SUFFIX)}
        == set(MONEY_COLUMNS)
    )
    assert len(money) == 13
    for name in money:
        words = LABELS[name].label + LABELS[name].description
        assert not re.search(r"\d", words), name
        assert "công cụ tài chính" in words  # where the amount is seen


def test_no_sentence_gives_a_verdict_or_a_cause() -> None:
    for text in all_words():
        low = text.lower()
        for word in BANNED:
            assert word not in low, (word, text)


def test_a_sentence_says_what_the_model_did_not_what_the_account_did() -> None:
    assert "dự đoán của mô hình" in EFFECT["increase"]
    assert "làm tăng điểm rủi ro" in EFFECT["increase"]
    assert "làm giảm điểm rủi ro" in EFFECT["decrease"]


def test_labels_are_distinct_so_two_columns_never_read_alike() -> None:
    labels = [lab.label for lab in LABELS.values()]
    assert len(set(labels)) == len(labels)
    assert all(lab.description.strip() for lab in LABELS.values())
