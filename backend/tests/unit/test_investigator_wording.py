"""Summary acceptance at the investigator entry point, with a scripted model."""

import json
from collections.abc import Mapping
from datetime import timedelta
from typing import Any

import pytest

from ekyc.agent.investigator import investigate
from ekyc.agent.investigator.wording import Wording
from ekyc.agent.llm import DisabledLLM, LLMInvalidOutput, LLMUnavailable, ObservedLLM, T
from ekyc.contracts.alert import FeatureContribution
from ekyc.observe import SpanRecord, collecting_spans
from tests.unit.test_investigator import (
    ALERT,
    END,
    MANY,
    OUT,
    START,
    TOOLS,
    _txn,
    explanation,
)

SENT = "Số giao dịch đã gửi (tài khoản gửi)"
PEERS = "Số tài khoản đã chuyển đến (tài khoản gửi)"
FAITHFUL = f"{SENT} có giá trị 37 và làm tăng điểm rủi ro. Tổng tiền gửi là 53.00 USD."
DOWN = FeatureContribution(feature="from_fan_out", value=3, shap=-0.25)


class Scripted(DisabledLLM):
    def __init__(self, answer: str | Exception) -> None:
        self.answer = answer
        self.asked: list[tuple[str, Mapping[str, Any], type]] = []

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type[T]
    ) -> T:
        self.asked.append((prompt_id, data, schema))
        if isinstance(self.answer, Exception):
            raise self.answer
        return schema.model_validate({"text": self.answer})


def test_a_grounded_summary_keeps_evidence_and_marks_its_prompt_version() -> None:
    llm = Scripted(FAITHFUL)
    baseline, _ = investigate(ALERT, explanation(OUT), MANY, END, tools=TOOLS)
    note, _ = investigate(
        ALERT, explanation(OUT), MANY, END, tools=TOOLS, llm=ObservedLLM(llm)
    )

    assert note.summary == FAITHFUL
    assert (note.prompt_version, note.provenance_checked) == (
        "investigator_system/v2",
        True,
    )
    assert (note.facts, note.reasons, note.tool_call_ids) == (
        baseline.facts,
        baseline.reasons,
        baseline.tool_call_ids,
    )
    assert llm.asked == [
        (
            "investigator_system/v2",
            {
                "facts": note.facts.model_dump(mode="json"),
                "reasons": [
                    {
                        "reason_code": "TXN_COUNT",
                        "label": SENT,
                        "value": "37",
                        "direction": "increase",
                        "description": note.reasons[0].description,
                        "merged": 1,
                    }
                ],
            },
            Wording,
        )
    ]


@pytest.mark.parametrize(
    ("draft", "code"),
    [
        ("Đã gửi 999 giao dịch.", "number"),
        (FAITHFUL.replace("37", "38"), "number"),
        (FAITHFUL.replace("53.00", "53.01"), "number"),
        ("Giá trị nổi bật là 42.90.", "number"),  # a tool's maximum, outside the note
        ("Số giao dịch đã gửi là 37 triệu.", "number"),
        ("Số giao dịch đã gửi là 37%.", "number"),
        ("Tổng gửi dùng Japanese Yen.", "currency"),
        ("Tổng gửi dùng gbp.", "currency"),
        ("Tổng gửi dùng USD và GBP.", "currency"),
        ("Tổng tiền gửi là 53.00 EUR.", "currency"),
        ("Tài khoản liên quan là bank/invented.", "account"),
        ("Tài khoản số INV123 có liên quan.", "account"),
        ("Không có giao dịch gửi.", "negation"),
        ("Chưa có dữ liệu.", "negation"),
        (f"{SENT} làm giảm điểm rủi ro.", "direction"),
        (f"{PEERS} làm tăng điểm rủi ro.", "direction"),
        (f"{PEERS} tăng, {SENT} giảm.", "direction"),
        ("Yếu tố này làm tăng điểm rủi ro.", "direction"),
        ("Tài khoản rửa tiền.", "banned_word"),
        ("Số giao dịch khiến điểm cao.", "banned_word"),
        ("Khóa tài khoản.", "banned_word"),
        ("A. B. C.", "format"),
        ("a" * 301, "too_long"),
        (" ", "empty"),
        (LLMInvalidOutput("bad schema"), "llm_invalid_output"),
        (LLMUnavailable("timeout"), "llm_unavailable"),
    ],
)
def test_failed_summary_keeps_the_exact_deterministic_note(
    draft: str | Exception, code: str
) -> None:
    expl = explanation(OUT, DOWN)
    baseline, _ = investigate(ALERT, expl, MANY, END, tools=TOOLS)
    spans: list[SpanRecord] = []
    with collecting_spans(spans.append):
        note, _ = investigate(ALERT, expl, MANY, END, tools=TOOLS, llm=Scripted(draft))

    assert note == baseline
    wording = next(span for span in spans if span.name == "investigator.wording")
    assert (wording.fields["outcome"], wording.fields["reason"]) == ("fallback", code)


@pytest.mark.parametrize(
    "summary",
    [
        f"{SENT} làm tăng điểm rủi ro, trong khi {PEERS} làm giảm điểm.",
        "Tài khoản bank/demo có giao dịch với bank/peer27.",
    ],
)
def test_a_summary_can_highlight_a_subset_of_evidence(summary: str) -> None:
    note, _ = investigate(
        ALERT, explanation(OUT, DOWN), MANY, END, tools=TOOLS, llm=Scripted(summary)
    )

    assert note.summary == summary


# the shape of the 2026-12-08 production replay: every reason raised the score, one names
# the payment format ACH
UP_ONLY = explanation(
    FeatureContribution(feature="payment_format_ach", value=1, shap=0.9),
    FeatureContribution(feature="from_cross_currency_share", value=0.5, shap=0.4),
)


@pytest.mark.parametrize(
    "summary",
    [
        # seen live: ACH is the payment format named by a reason, not a currency code
        "Tài khoản bank/demo thực hiện giao dịch qua ACH và đổi tiền tệ, làm tăng điểm mô hình.",
        # seen live: the direction in its own clause, true of every reason
        "Tài khoản bank/demo dùng USD và EUR, đồng thời ACH cũng góp phần làm tăng điểm mô hình.",
    ],
)
def test_a_live_summary_about_reasons_that_all_raised_the_score_is_kept(
    summary: str,
) -> None:
    note, _ = investigate(ALERT, UP_ONLY, MANY, END, tools=TOOLS, llm=Scripted(summary))

    assert note.summary == summary


@pytest.mark.parametrize(
    ("summary", "code"),
    [
        ("Tài khoản bank/demo dùng ABC.", "currency"),  # capitals no evidence names
        ("Các yếu tố làm giảm điểm mô hình.", "direction"),  # every reason raised it
    ],
)
def test_a_summary_beyond_reasons_that_all_raised_the_score_falls_back(
    summary: str, code: str
) -> None:
    spans: list[SpanRecord] = []
    with collecting_spans(spans.append):
        note, _ = investigate(
            ALERT, UP_ONLY, MANY, END, tools=TOOLS, llm=Scripted(summary)
        )

    assert note.summary is None
    wording = next(span for span in spans if span.name == "investigator.wording")
    assert wording.fields["reason"] == code


def test_only_typed_evidence_before_as_of_reaches_the_model() -> None:
    llm = Scripted("Tổng tiền gửi là 42.90 USD. Không có giao dịch nhận.")
    rows = (
        _txn("seen", 1, "demo", "seen", "42.90"),
        _txn("boundary", 2, "demo", "boundary", "888.00"),
        _txn("future", 3, "demo", "future", "999.00"),
    )
    note, _ = investigate(
        ALERT, explanation(OUT), rows, START + timedelta(hours=2), tools=TOOLS, llm=llm
    )

    ((_, data, _),) = llm.asked
    assert set(data) == {"facts", "reasons"}
    assert data["reasons"] == []
    assert data["facts"]["sent_totals"] == [{"amount": "42.90", "currency": "USD"}]
    assert data["facts"]["related_accounts"] == ["bank/seen"]
    assert all(
        s not in json.dumps(data)
        for s in ("boundary", "future", "888.00", "999.00", "37")
    )
    assert note.summary == llm.answer
