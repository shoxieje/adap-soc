"""#12 feature labels: what each model input is called and means, for the reviewer (Vietnamese).

One entry per column of `model.GRAPH_MODEL_INPUTS` (`MODEL_INPUTS` and the graph features): a `reason_code` (a fixed upper-case id; the
columns of one family share it, e.g. both sides' number of currencies), the `group` of the code,
a short `label`, a one-sentence `description` of what the column measures, and its `unit`.
Plain text, written by hand: no model and no LLM makes these words.

The wording is about the model's prediction, never about the account: a SHAP term says how a
feature moved the score, not why an account behaved so, and a score is not a finding. So no
description says or implies what an account did beyond the number (nothing like a verdict or a
cause); the words are checked by `tests/unit/test_aml_labels.py`.

Money stays hidden. A column in US Dollars (`*_usd_equiv`) is a model input only (data.md §5):
its `unit` is `money`, its description names the factor without a number, and the amount itself
comes from the finance tools.

Velocity rules (B1, D-041) keep their own names as reason codes: they are the evidence an alert
already carries in `velocity_rule_hits`. Their descriptions read the thresholds from
`rules.py`, so a changed minimum changes the sentence too.

A column added to the model inputs has no label until it is added here: `LABELS` is built from
the lists of the feature modules (the graph features, D-042, included), so a missing family
raises at import, and the test names any column left out. A model without the graph features
simply never contributes those columns to an alert.
"""

from dataclasses import dataclass
from typing import Literal

from ekyc.risk.aml.features import (
    ACCOUNT_FEATURES,
    PAYMENT_FORMATS,
    SIDES,
)
from ekyc.risk.aml.graph_features import NODE_FEATURES
from ekyc.risk.aml.model import MODEL_INPUTS, MONEY_SUFFIX
from ekyc.risk.aml.rules import (
    BURST_OUT_MIN,
    PASS_THROUGH_TENTHS,
    RAPID_FAN_IN_MIN,
    RAPID_FAN_OUT_MIN,
    RULES,
)

HIDDEN = "ẩn"  # an amount in US Dollars: the finance tools show it, this never does
Direction = Literal["increase", "decrease"]
# how a SHAP term moved the score: a statement about the model's prediction, nothing else
EFFECT: dict[Direction, str] = {
    "increase": "Trong dự đoán của mô hình, yếu tố này làm tăng điểm rủi ro.",
    "decrease": "Trong dự đoán của mô hình, yếu tố này làm giảm điểm rủi ro.",
}
EFFECT_RULE_NO_SHAP = "Luật tần suất này được kích hoạt trong cảnh báo."
MERGED = "Đã gộp {n} yếu tố cùng loại; giá trị là của yếu tố lớn nhất."

Unit = Literal["flag", "count", "share", "money"]
Group = Literal[
    "velocity",
    "payment_format",
    "currency",
    "counterparty",
    "activity",
    "amount",
    "graph",
]


@dataclass(frozen=True)
class FeatureLabel:
    reason_code: str
    group: Group
    label: str  # short, for a list
    description: str  # one sentence: what the column measures
    unit: Unit


# `{who}` is "tài khoản gửi" (the sending account of the transaction) or "tài khoản nhận".
WHO = {"from": "tài khoản gửi", "to": "tài khoản nhận"}

# per account and window (features.py `ACCOUNT_FEATURES`): code, group, label, description, unit
_ACCOUNT: dict[str, tuple[str, Group, str, str, Unit]] = {
    "out_degree": (
        "TXN_COUNT",
        "activity",
        "Số giao dịch đã gửi",
        "Số giao dịch mà {who} đã gửi đi trong ngày",
        "count",
    ),
    "in_degree": (
        "TXN_COUNT",
        "activity",
        "Số giao dịch đã nhận",
        "Số giao dịch mà {who} đã nhận trong ngày",
        "count",
    ),
    "fan_out": (
        "FAN_OUT_COUNTERPARTIES",
        "counterparty",
        "Số tài khoản đã chuyển đến",
        "Số tài khoản khác nhau mà {who} đã chuyển tiền đến trong ngày",
        "count",
    ),
    "fan_in": (
        "FAN_IN_COUNTERPARTIES",
        "counterparty",
        "Số tài khoản đã nhận tiền từ",
        "Số tài khoản khác nhau mà {who} đã nhận tiền từ trong ngày",
        "count",
    ),
    "n_counterparties": (
        "MANY_COUNTERPARTIES",
        "counterparty",
        "Số đối tác giao dịch",
        "Số tài khoản khác nhau mà {who} đã giao dịch cùng, gửi hoặc nhận, trong ngày",
        "count",
    ),
    "n_txns": (
        "TXN_COUNT",
        "activity",
        "Tổng số giao dịch",
        "Tổng số giao dịch, gửi và nhận, của {who} trong ngày",
        "count",
    ),
    "n_currencies": (
        "MULTI_CURRENCY",
        "currency",
        "Số loại tiền tệ",
        "Số loại tiền tệ khác nhau mà {who} đã dùng để gửi hoặc nhận trong ngày",
        "count",
    ),
    "cross_currency_share": (
        "CROSS_CURRENCY",
        "currency",
        "Tỷ lệ giao dịch đổi tiền tệ",
        "Tỷ lệ giao dịch của {who} trong ngày có tiền tệ gửi khác tiền tệ nhận",
        "share",
    ),
    "n_payment_formats": (
        "MULTI_PAYMENT_FORMAT",
        "payment_format",
        "Số hình thức thanh toán",
        "Số hình thức thanh toán khác nhau mà {who} đã dùng trong ngày",
        "count",
    ),
}
# per account and day (graph_features.py `NODE_FEATURES`): the same five fields
_NODE: dict[str, tuple[str, Group, str, str, Unit]] = {
    "reach_in2": (
        "REACH_IN_TWO_STEPS",
        "graph",
        "Số tài khoản trong hai bước chuyển vào",
        "Số tài khoản khác nhau mà tiền có thể đã đi từ đó đến {who} qua tối đa hai lần chuyển trong ngày",
        "count",
    ),
    "reach_out2": (
        "REACH_OUT_TWO_STEPS",
        "graph",
        "Số tài khoản trong hai bước chuyển ra",
        "Số tài khoản khác nhau mà tiền từ {who} có thể đã đi đến qua tối đa hai lần chuyển trong ngày",
        "count",
    ),
    "via_in": (
        "MANY_PATHS_IN",
        "graph",
        "Số trung gian nhiều nhất, chiều vào",
        "Số tài khoản trung gian nhiều nhất mà tiền từ một tài khoản khác có thể đã đi qua để đến {who} trong hai lần chuyển trong ngày",
        "count",
    ),
    "via_out": (
        "MANY_PATHS_OUT",
        "graph",
        "Số trung gian nhiều nhất, chiều ra",
        "Số tài khoản trung gian nhiều nhất mà tiền từ {who} có thể đã đi qua để đến một tài khoản khác trong hai lần chuyển trong ngày",
        "count",
    ),
}
_SEE_FINANCE = "là một yếu tố đóng góp vào điểm; xem số tiền bằng công cụ tài chính"


def _add_amounts() -> None:
    for kind, code, done in (
        ("out", "AMOUNT_SENT", "đã gửi"),
        ("in", "AMOUNT_RECEIVED", "đã nhận"),
    ):
        for stat, what in (
            ("sum", "tổng"),
            ("mean", "trung bình"),
            ("max", "lớn nhất"),
        ):
            _ACCOUNT[f"{kind}_amount_{stat}_usd_equiv"] = (
                code,
                "amount",
                f"Số tiền {done}, {what}",
                f"Số tiền quy đổi ({what} số tiền {done} của {{who}} trong ngày) {_SEE_FINANCE}",
                "money",
            )


_add_amounts()

# the seven formats of `PAYMENT_FORMATS`, by their suffix
_FORMAT_VI = {
    "ach": "ACH (chuyển khoản tự động)",
    "bitcoin": "Bitcoin",
    "cash": "tiền mặt",
    "cheque": "séc",
    "credit_card": "thẻ tín dụng",
    "reinvestment": "tái đầu tư",
    "wire": "chuyển khoản ngân hàng (wire)",
}

_PER_PCT = f"{PASS_THROUGH_TENTHS[0] * 10}% đến {PASS_THROUGH_TENTHS[1] * 10}%"
# velocity rules (rules.py `RULES`): label, description. The code is the rule's own name.
_RULE: dict[str, tuple[str, str]] = {
    "RAPID_FAN_OUT": (
        "Phân tán tiền nhanh",
        f"Trong một giờ, tài khoản gửi đã chuyển tiền đến từ {RAPID_FAN_OUT_MIN} tài khoản khác nhau trở lên",
    ),
    "RAPID_FAN_IN": (
        "Tiền dồn về nhanh",
        f"Trong một giờ, tài khoản nhận đã nhận tiền từ {RAPID_FAN_IN_MIN} tài khoản khác nhau trở lên",
    ),
    "BURST_OUT": (
        "Chuyển liên tiếp",
        f"Trong một giờ, tài khoản gửi đã chuyển từ {BURST_OUT_MIN} giao dịch trở lên cho các tài khoản khác",
    ),
    "PASS_THROUGH": (
        "Chuyển tiếp",
        "Trong một giờ, tài khoản gửi đã nhận tiền từ các tài khoản khác rồi chuyển đi "
        f"khoảng {_PER_PCT} số tiền đó",
    ),
}


def _build() -> dict[str, FeatureLabel]:
    labels: dict[str, FeatureLabel] = {}
    for side in SIDES:
        for name in ACCOUNT_FEATURES:
            code, group, label, description, unit = _ACCOUNT[name]
            who = WHO[side]
            labels[f"{side}_{name}"] = FeatureLabel(
                code, group, f"{label} ({who})", description.format(who=who), unit
            )
    for side in SIDES:
        for name in NODE_FEATURES:
            code, group, label, description, unit = _NODE[name]
            who = WHO[side]
            labels[f"{side}_{name}"] = FeatureLabel(
                code, group, f"{label} ({who})", description.format(who=who), unit
            )
    labels["cycle_len"] = FeatureLabel(
        "SHORT_CYCLE",
        "graph",
        "Độ dài vòng chuyển tiền ngắn nhất",
        "Độ dài, từ 2 đến 4, của vòng ngắn nhất đưa tiền từ tài khoản nhận quay lại tài khoản gửi "
        "qua các giao dịch trong ngày; 0 nếu giao dịch không nằm trên vòng nào",
        "count",
    )
    labels["amount_usd_equiv"] = FeatureLabel(
        "AMOUNT_THIS_TXN",
        "amount",
        "Số tiền của giao dịch",
        f"Số tiền quy đổi của giao dịch này {_SEE_FINANCE}",
        "money",
    )
    for flag in PAYMENT_FORMATS.values():
        labels[f"payment_format_{flag}"] = FeatureLabel(
            "PAYMENT_FORMAT",
            "payment_format",
            f"Hình thức thanh toán: {_FORMAT_VI[flag]}",
            f"Giao dịch này có dùng hình thức thanh toán {_FORMAT_VI[flag]} hay không",
            "flag",
        )
    for rule in RULES:
        label, description = _RULE[rule]
        labels[rule] = FeatureLabel(rule, "velocity", label, description, "flag")
    return labels


LABELS: dict[str, FeatureLabel] = _build()
CODES = {lab.reason_code for lab in LABELS.values()}
MONEY_COLUMNS = frozenset(c for c in MODEL_INPUTS if c.endswith(MONEY_SUFFIX))
