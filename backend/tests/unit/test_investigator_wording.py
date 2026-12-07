"""The LLM may reword the investigator's note and nothing else: a wording that adds, drops or
changes a number, a currency, a reason or a verdict is thrown away and the template stands.
Scripted LLM, synthetic data: no model is called."""

import json
import logging
import re
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any

import pytest

from ekyc.agent.investigator import InvestigationTools, investigate
from ekyc.agent.investigator.wording import PROMPT_ID, Wording
from ekyc.agent.llm import DisabledLLM, LLMInvalidOutput, LLMUnavailable, ObservedLLM
from ekyc.contracts.alert import FeatureContribution
from ekyc.risk.aml.rules import RULES
from tests.unit.test_investigator import (
    ALERT,
    END,
    ERROR,
    MANY,
    OUT,
    RULE,
    START,
    TOOLS,
    VARIANTS,
    _txn,
    explanation,
)

TEXT = VARIANTS["full"][0]
EMPTY_ROWS = (_txn("o", -5, "demo", "p", "42.90"), _txn("x", 2, "x", "y", "9.99"))
ARGS: dict[str, tuple[Any, Any, Any, Any]] = {
    "empty": (ALERT, None, EMPTY_ROWS, END),
    "full": (ALERT, explanation(OUT), MANY, END),
    "rule": (
        ALERT.model_copy(update={"velocity_rule_hits": [RULES[0]]}),
        explanation(OUT, RULE),
        MANY,
        END,
    ),
    "check_error": (ALERT.model_copy(update=ERROR), None, MANY, END),
    "cutoff": (ALERT, explanation(OUT), MANY, START + timedelta(hours=3)),
}


class Scripted:
    """An LLM that answers `say(data)`, or raises, and remembers what it was asked."""

    def __init__(self, say: Callable[[Mapping[str, Any]], str] | Exception) -> None:
        self.say = say
        self.asked: list[tuple[str, Mapping[str, Any], type]] = []

    def structured(
        self, *, prompt_id: str, data: Mapping[str, Any], schema: type
    ) -> Any:
        self.asked.append((prompt_id, data, schema))
        if isinstance(self.say, Exception):
            raise self.say
        return schema(text=self.say(data))


def note_with(llm: Any, name: str = "full", **kw: Any) -> tuple[str, str, bool]:
    alert, expl, rows, as_of = ARGS[name]
    note, _ = investigate(
        alert,
        expl,
        kw.get("rows", rows),
        kw.get("as_of", as_of),
        tools=TOOLS,
        llm=llm,
    )
    return note.text, note.prompt_version, note.provenance_checked


def reworded(data: Mapping[str, Any]) -> str:
    return "Ghi chú tóm lược. " + str(data["template_note"]).replace("\n", " ")


@pytest.mark.parametrize("name", VARIANTS)
def test_a_disabled_llm_gives_the_template_note_character_for_character(
    name: str,
) -> None:
    text, calls, _ = VARIANTS[name]

    for llm in (DisabledLLM(), ObservedLLM(DisabledLLM())):
        note, again = investigate(*ARGS[name], tools=TOOLS, llm=llm)
        assert note.text == text and note.prompt_version == "template-vi-v1"
        assert note.tool_call_ids == [c.id for c in again]
        assert [c.name for c in again] == [c.name for c in calls]


@pytest.mark.parametrize("name", VARIANTS)
def test_a_valid_wording_is_used_and_says_which_prompt_wrote_it(name: str) -> None:
    llm = Scripted(reworded)

    text, version, checked = note_with(llm, name)

    assert text == "Ghi chú tóm lược. " + VARIANTS[name][0].replace("\n", " ")
    assert (version, checked) == (PROMPT_ID, True)
    assert [(p, s) for p, _, s in llm.asked] == [(PROMPT_ID, Wording)]


def label_of(template: str) -> str:
    return re.search(r"^- (.+?) \(", template, re.M).group(1)  # type: ignore[union-attr]


# what a wording does to the template -> (the change, the reason logged)
MUTATIONS: dict[str, tuple[Callable[[str], str], str]] = {
    "invented number": (lambda t: t + " Có 77 giao dịch.", "number"),
    "changed number": (lambda t: t.replace("53.00", "87.20", 1), "number"),
    "dropped number": (lambda t: t.replace("53.00", "", 1), "number"),
    "added currency": (lambda t: t + " Tương đương GBP.", "currency"),
    "added account": (lambda t: t + " Liên quan bank/other.", "account"),
    "verdict": (lambda t: t + " Đây là hành vi rửa tiền.", "banned_word"),
    "cause": (lambda t: t + " Điểm cao khiến tài khoản bị chú ý.", "banned_word"),
    "negated reason": (lambda t: t.replace(label_of(t), "đặc điểm khác"), "reason"),
    "added negation": (lambda t: t + " Không có điều gì khác.", "negation"),
    "added claim": (lambda t: t + " Tài khoản hoạt động ổn định." * 20, "too_long"),
    "blank": (lambda _: "   ", "empty"),
    "sign flipped": (lambda t: t.replace("53.00", "-53.00", 1), "number"),
    "percent added": (lambda t: t.replace("53.00", "53.00%", 1), "number"),
    "thousands mark": (lambda t: t.replace("105.70", "1,05.70", 1), "number"),
    "currency swapped": (lambda t: t.replace("53.00 USD", "53.00 EUR", 1), "currency"),
    "amount moved": (
        lambda t: t.replace("7.85 EUR, 53.00 USD", "7.85 USD, 53.00 EUR", 1),
        "currency",
    ),
    "dropped account": (lambda t: t.replace("demo", "", 1), "account"),
    "lock advice": (lambda t: t + " Đề xuất khóa tài khoản.", "banned_word"),
    "lock advice, accent split": (
        lambda t: t + " Nên kho\u0301a tài khoản.",
        "banned_word",
    ),
    "english action": (lambda t: t + " Please lock the account.", "banned_word"),
    "approve": (lambda t: t + " Approve.", "banned_word"),
    "suspicion": (lambda t: t + " Tài khoản nghi ngờ.", "banned_word"),
    "direction flipped": (lambda t: t.replace("làm tăng", "làm giảm"), "direction"),
    "reason label lower-cased away": (
        lambda t: t.replace(label_of(t), "yếu tố khác"),
        "reason",
    ),
}


@pytest.mark.parametrize("name", MUTATIONS)
def test_a_wording_that_adds_drops_or_changes_something_falls_back_and_says_why(
    name: str, caplog: pytest.LogCaptureFixture
) -> None:
    change, why = MUTATIONS[name]
    with caplog.at_level(logging.INFO, logger="ekyc"):
        got = note_with(Scripted(lambda d: change(d["template_note"])))

    assert got == (TEXT, "template-vi-v1", True)
    logged = [
        json.loads(r.getMessage())
        for r in caplog.records
        if '"investigator.wording"' in r.getMessage()
    ]
    assert [(e["outcome"], e["reason"]) for e in logged] == [("fallback", why)]


# the shape seen live: what each reason measures names a currency or the payment format, and
# a merged reason says how many terms it merged
LIVE = (
    ALERT,
    explanation(
        FeatureContribution(feature="payment_format_ach", value=1, shap=0.9),
        FeatureContribution(feature="amount_usd_equiv", value=53, shap=0.8),
        FeatureContribution(feature="from_cross_currency_share", value=0.5, shap=0.4),
        FeatureContribution(feature="to_cross_currency_share", value=0.25, shap=0.2),
    ),
    MANY,
    END,
)


def live_note(llm: Any) -> tuple[str, str]:
    note, _ = investigate(*LIVE, tools=TOOLS, llm=llm)
    return note.text, note.prompt_version


def reason_texts() -> list[str]:
    _, calls = investigate(*LIVE, tools=TOOLS, llm=DisabledLLM())
    return [
        item.text
        for call in calls
        if call.name == "reasons" and isinstance(call.result, list)
        for item in call.result
    ]


def condensed(change: Callable[[str], str] = lambda t: t) -> Scripted:
    """A wording that drops what each reason measures and says once which way the reasons
    moved the score, as the live answers did; then applies `change`."""

    def say(data: Mapping[str, Any]) -> str:
        text = str(data["template_note"])
        for measured in reason_texts():
            text = text.replace(". " + measured, ".")
        text = text.replace("Lý do từ mô hình", "Các yếu tố làm tăng điểm rủi ro")
        return change(text)

    return Scripted(say)


def test_a_wording_that_condenses_what_each_reason_measures_is_used() -> None:
    """What a reason measures is explanation, not evidence: a wording may shorten it, the
    currency, payment format and merge count it names included. Seen live: all eight
    answers of a replay day were thrown away for this."""
    texts = " ".join(reason_texts())
    assert "US Dollar" in texts and "ACH" in texts and "Đã gộp 2" in texts

    text, version = live_note(condensed())

    assert version == PROMPT_ID
    assert "Đã gộp" not in text and "quy đổi ra US Dollar" not in text


@pytest.mark.parametrize(
    "change",
    [
        lambda t: t.replace("53.00", "", 1),  # an amount dropped
        lambda t: t.replace("53.00 USD", "53.00 EUR", 1),  # its currency changed
        lambda t: t.replace("(50%)", "", 1),  # a reason's value dropped
        lambda t: t + " Trong 3 ngày.",  # a digit the template does not have
        lambda t: t + " Tương đương GBP.",  # a currency the template does not have
        lambda t: t.replace("làm tăng", "làm giảm"),  # the direction flipped
        lambda t: (
            t + " Không có tài khoản khác."
        ),  # a negation the template does not have
    ],
)
def test_a_condensed_wording_must_still_keep_every_evidence_value(
    change: Callable[[str], str],
) -> None:
    template = live_note(DisabledLLM())[0]
    assert change(template) != template

    assert live_note(condensed(change)) == (template, "template-vi-v1")


@pytest.mark.parametrize(
    "failure",
    [LLMUnavailable("down"), LLMUnavailable("timeout"), LLMInvalidOutput("schema")],
)
def test_an_llm_that_fails_or_times_out_leaves_the_template(failure: Exception) -> None:
    assert note_with(Scripted(failure)) == (TEXT, "template-vi-v1", True)


def test_an_empty_answer_leaves_the_template() -> None:
    assert note_with(Scripted(lambda _: "")) == (TEXT, "template-vi-v1", True)


def test_the_llm_gets_the_template_and_the_tool_results_and_nothing_after_as_of() -> (
    None
):
    rows = (
        _txn("in", 1, "demo", "peer", "42.90"),
        _txn("after", 3, "peer", "future", "999.00"),
    )
    llm = Scripted(reworded)

    text, _, _ = note_with(llm, rows=rows, as_of=START + timedelta(hours=2))

    _, data, _ = llm.asked[0]
    sent = json.dumps(data)  # typed data only: it must serialise
    assert set(data) == {"template_note", "tool_results"}
    assert "42.90" in sent and "999.00" not in sent and "future" not in sent
    assert "future" not in text and "999.00" not in text
    assert [t["tool"] for t in data["tool_results"]] == [
        "account_summary",
        "amount_totals",
        "related_accounts",
    ]


def test_the_llm_has_no_way_to_call_a_tool_or_write() -> None:
    llm = Scripted(reworded)

    note_with(llm)

    assert set(Wording.model_fields) == {"text"}
    assert set(InvestigationTools.__dataclass_fields__) == {
        "window",
        "account_summary",
        "amount_totals",
        "related_accounts",
        "reasons",
    }
    assert (
        len(llm.asked) == 1
    )  # one structured call; nothing is handed over to act with


def real_currency_rows() -> tuple[Any, ...]:
    return tuple(
        r.model_copy(
            update={
                "payment_currency": "US Dollar"
                if r.payment_currency == "USD"
                else "Euro",
                "receiving_currency": "Bitcoin",
            }
        )
        for r in MANY
    )


def test_currencies_are_judged_as_the_data_spells_them() -> None:
    rows = real_currency_rows()
    template = note_with(DisabledLLM(), rows=rows)[0]
    assert "US Dollar" in template and "Bitcoin" in template

    ok = note_with(Scripted(reworded), rows=rows)
    assert ok[1] == PROMPT_ID

    changes: list[Callable[[str], str]] = [
        lambda t: t.replace("US Dollar", "Euro"),  # one currency changed to another
        lambda t: t.replace("Bitcoin", "Rupee"),
        lambda t: t.replace("US Dollar", ""),  # one dropped
        lambda t: t + " Khoảng 5 Yen.",
    ]
    for change in changes:
        llm = Scripted(lambda d, c=change: c(str(d["template_note"])))  # type: ignore[misc]
        assert note_with(llm, rows=rows)[:2] == (template, "template-vi-v1")


def test_every_currency_the_data_has_is_known_to_the_guard() -> None:
    import json
    from pathlib import Path

    from ekyc.agent.guardrails.wording import CURRENCY_NAMES

    fx = json.loads(Path("../data/manifests/fx-v1.json").read_text())
    assert set(CURRENCY_NAMES) == set(fx["units_per_usd"])


def test_a_dropped_negation_leaves_the_template() -> None:
    template = note_with(DisabledLLM(), "empty")[0]
    got = note_with(
        Scripted(
            lambda d: (
                str(d["template_note"])
                .replace("Không có lý do", "Có lý do")
                .replace("Không có giao dịch", "Có giao dịch")
            )
        ),
        "empty",
    )
    assert got[:2] == (template, "template-vi-v1")


def test_an_llm_that_raises_invalid_output_is_logged_apart_from_one_that_is_down(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="ekyc"):
        note_with(Scripted(LLMInvalidOutput("schema")))
        note_with(Scripted(LLMUnavailable("down")))
    reasons = [
        json.loads(r.getMessage())["reason"]
        for r in caplog.records
        if '"investigator.wording"' in r.getMessage()
    ]
    assert reasons == ["llm_invalid_output", "llm_unavailable"]
