"""The investigator's note: every number is a tool's, nothing leaks past `as_of`, and the note
says what the model did, never what the account did or why. Synthetic data only."""

import dataclasses
import re
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import BaseModel

from ekyc.agent.guardrails.numbers import numbers_come_from_tools
from ekyc.agent.guardrails.wording import has_banned_word
from ekyc.agent.investigator import (
    InvestigationTools,
    ToolCall,
    investigate,
)
from ekyc.agent.llm import DisabledLLM, ObservedLLM
from ekyc.contracts.alert import (
    Alert,
    AlertExplanation,
    FeatureContribution,
    InvestigationNote,
    TransactionExplanation,
)
from ekyc.contracts.finance import (
    AccountSummary,
    AmountTotals,
    FinanceSource,
    FinanceWindow,
    RelatedAccounts,
)
from ekyc.contracts.transaction import Transaction
from ekyc.observe import SpanRecord, collecting_spans
from ekyc.risk.aml.reasons import Reason, reasons
from ekyc.risk.aml.rules import RULES
from ekyc.risk.tools.finance import (
    account_summary,
    amount_totals,
    related_accounts,
)

TOOLS = InvestigationTools(
    FinanceWindow, account_summary, amount_totals, related_accounts, reasons
)
START = datetime(2026, 1, 1)
END = START + timedelta(days=1)
ALERT = Alert(
    alert_id="alert-demo",
    account_id="bank/demo",
    window_start=START,
    window_end=END,
    opened_at=END,
    transaction_ids=["sent"],
    score=0.87,
    threshold=0.8,
)
OUT = FeatureContribution(feature="from_out_degree", value=37, shap=0.5)
RULE = FeatureContribution(feature=RULES[0], value=1, shap=0.1)
NAMES = ("account_summary", "amount_totals", "related_accounts", "reasons")
Run = tuple[InvestigationNote, tuple[ToolCall, ...]]


def explanation(*terms: FeatureContribution) -> AlertExplanation:
    item = TransactionExplanation(
        transaction_id="sent", score=0.87, contributions=list(terms)
    )
    return AlertExplanation(model_version="demo", items=[item])


def _txn(txn_id: str, hour: int, sender: str, receiver: str, paid: str) -> Transaction:
    return Transaction(
        txn_id=txn_id,
        at=START + timedelta(hours=hour),
        from_account=f"bank/{sender}",
        to_account=f"bank/{receiver}",
        amount_paid=Decimal(paid),
        payment_currency="USD",
        amount_received=Decimal("105.70"),
        receiving_currency="EUR",
        payment_format="ACH",
    )


MANY = (
    _txn("a", 1, "demo", "peer27", "42.90"),
    _txn("b", 2, "demo", "peer27", "10.10"),
    _txn("c", 3, "demo", "peer9", "7.85").model_copy(
        update={"payment_currency": "EUR"}
    ),
    _txn("d", 4, "peer53", "demo", "87.20"),
)


def run(
    alert: Alert = ALERT,
    expl: AlertExplanation | None = explanation(OUT),
    rows: Iterable[Transaction] = MANY,
    as_of: datetime = END,
) -> Run:
    return investigate(alert, expl, rows, as_of, tools=TOOLS)


def results(calls: tuple[ToolCall, ...]) -> str:
    out = []
    for call in calls:
        for model in call.result if isinstance(call.result, list) else [call.result]:
            assert isinstance(model, BaseModel)
            out.append(model.model_dump_json())
    return "\n".join(out)


ERROR = {"flag": "CHECK_ERROR", "score": None, "error_reasons": ["MODEL_MISSING"]}
VARIANTS = {
    "empty": run(  # rows five hours before the window and between two other accounts
        expl=None,
        rows=(_txn("o", -5, "demo", "p", "42.90"), _txn("x", 2, "x", "y", "9.99")),
    ),
    "full": run(),
    "rule": run(
        ALERT.model_copy(update={"velocity_rule_hits": [RULES[0]]}),
        explanation(OUT, RULE),
    ),
    "check_error": run(ALERT.model_copy(update=ERROR), None),
    "cutoff": run(as_of=START + timedelta(hours=3)),
}


@pytest.mark.parametrize("name", VARIANTS)
def test_evidence_is_grounded_and_complete_without_a_summary(name: str) -> None:
    note, calls = VARIANTS[name]
    content = note.model_dump_json(include={"facts", "reasons"})

    assert numbers_come_from_tools(content, calls)
    assert not has_banned_word(content)
    assert note.summary is note.prompt_version is None
    assert note.provenance_checked


def test_an_empty_window_has_explicit_empty_evidence() -> None:
    note, calls = VARIANTS["empty"]

    assert note.facts.account_id == "bank/demo"
    assert (
        note.facts.sent_count,
        note.facts.received_count,
        note.facts.counterparty_count,
    ) == (0, 0, 0)
    assert note.facts.sent_totals == note.facts.received_totals == []
    assert not note.facts.related_accounts
    assert not note.reasons
    assert tuple(c.name for c in calls) == NAMES[:3]


def test_a_row_at_as_of_or_after_it_is_in_neither_the_note_nor_a_tool_result() -> None:
    rows = (
        _txn("in", 1, "demo", "peer", "42.90"),
        _txn("at", 2, "demo", "boundary", "888.00"),
        _txn("after", 3, "peer", "future", "999.00"),
    )

    note, calls = run(rows=rows, as_of=START + timedelta(hours=2))

    seen = note.model_dump_json(include={"facts", "reasons"}) + results(calls)
    assert not [x for x in ("boundary", "future", "888.00", "999.00") if x in seen]
    assert note.facts.sent_totals[0].amount == Decimal("42.90")
    assert note.reasons == []
    assert all(c.arguments["txn_count"] == 1 for c in calls)


def test_the_tool_call_ids_are_complete_unique_and_in_the_order_called() -> None:
    note, calls = VARIANTS["full"]

    assert tuple(c.name for c in calls) == NAMES
    assert note.tool_call_ids == [c.id for c in calls]
    assert len(set(note.tool_call_ids)) == len(calls)
    assert all(re.fullmatch(r"[0-9a-f]{32}", c.id) for c in calls)
    args = {
        "account_id": "bank/demo",
        "txn_count": len(MANY),
        "window": FinanceWindow(start=START, end=END, as_of=END),
    }
    assert all(c.arguments == args for c in calls[:-1])
    assert len({id(c.arguments) for c in calls}) == len(calls)
    assert calls[-1].arguments == {
        "explanation": explanation(OUT),
        "velocity_rule_hits": (),
    }


def test_a_check_error_alert_gets_no_model_reasons_even_with_an_explanation() -> None:
    note, calls = VARIANTS["check_error"]
    assert note.reasons == []
    assert "reasons" not in [c.name for c in calls]
    assert "reasons" not in [c.name for c in run(ALERT.model_copy(update=ERROR))[1]]


def test_a_velocity_rule_the_alert_hit_comes_before_the_model_reasons() -> None:
    note, calls = VARIANTS["rule"]

    assert [r.value for r in note.reasons] == ["kích hoạt", "37"]
    assert calls[-1].arguments["velocity_rule_hits"] == (RULES[0],)


def test_a_rule_hit_without_shap_has_no_score_direction() -> None:
    note, _ = run(ALERT.model_copy(update={"velocity_rule_hits": [RULES[0]]}))
    rule = note.reasons[0]
    assert (rule.reason_code, rule.value, rule.direction) == (
        RULES[0],
        "kích hoạt",
        None,
    )


def test_an_amount_reason_exposes_no_amount() -> None:
    amount = FeatureContribution(feature="amount_usd_equiv", value=5505.18, shap=0.9)
    note, _ = run(expl=explanation(amount, OUT))

    assert note.reasons[0].label == "Số tiền của giao dịch"
    assert note.reasons[0].value is None
    assert "5505.18" not in note.model_dump_json()


def test_the_tools_are_read_only() -> None:
    names = {f.name for f in dataclasses.fields(InvestigationTools)}

    assert names == {"window", *NAMES}
    with pytest.raises(dataclasses.FrozenInstanceError):
        TOOLS.window = TOOLS.account_summary  # type: ignore[misc, assignment]
    assert {c.name for _, calls in VARIANTS.values() for c in calls} <= names


def test_disabled_llm_gives_the_same_complete_structured_note() -> None:
    rows = list(MANY)

    first, first_calls = investigate(
        ALERT, explanation(OUT), rows, END, tools=TOOLS, llm=DisabledLLM()
    )
    second, second_calls = investigate(
        ALERT, explanation(OUT), iter(MANY), END, tools=TOOLS, llm=DisabledLLM()
    )

    assert first.summary is None
    assert first.facts.model_dump() == {
        "account_id": "bank/demo",
        "sent_count": 3,
        "received_count": 1,
        "counterparty_count": 3,
        "sent_totals": [
            {"amount": Decimal("7.85"), "currency": "EUR"},
            {"amount": Decimal("53.00"), "currency": "USD"},
        ],
        "received_totals": [{"amount": Decimal("105.70"), "currency": "EUR"}],
        "related_accounts": ["bank/peer27", "bank/peer9", "bank/peer53"],
        "related_total_paths": None,
    }
    assert first.reasons[0].value == "37"
    assert first == second
    assert first_calls == second_calls
    assert rows == list(MANY)


def many_peers() -> tuple[Transaction, ...]:
    return tuple(_txn(f"p{i}", 1, "demo", f"peer{i:02d}", "1.00") for i in range(25))


def test_a_cut_list_of_related_accounts_keeps_the_tools_total() -> None:
    note, calls = run(rows=many_peers())

    related = calls[2].result
    assert isinstance(related, RelatedAccounts) and related.truncated
    assert len(note.facts.related_accounts) < 25
    assert note.facts.related_total_paths == 25
    assert VARIANTS["full"][0].facts.related_total_paths is None


def test_the_model_reasons_wait_until_the_alert_has_opened() -> None:
    opened = ALERT.model_copy(update={"opened_at": END + timedelta(hours=1)})

    assert "reasons" not in [c.name for c in run(opened, as_of=END)[1]]
    assert "reasons" in [c.name for c in run(opened, as_of=END + timedelta(hours=1))[1]]


def test_an_as_of_before_the_window_starts_is_refused() -> None:
    with pytest.raises(ValueError, match="before it starts"):
        run(as_of=START - timedelta(hours=1))


def test_investigation_emits_tool_spans_in_order_under_investigator_run() -> None:
    src = FinanceSource(account_id="bank/demo", start=START, end=END, rows=3)
    fake_tools = InvestigationTools(
        window=lambda *, start, end, as_of: FinanceWindow(
            start=start, end=end, as_of=as_of
        ),
        account_summary=lambda _a, _r, _w: AccountSummary(
            source=src,
            sent=2,
            received=1,
            counterparties=1,
            currencies=["USD"],
            payment_formats=["ACH"],
            first_at=START,
            last_at=END,
        ),
        amount_totals=lambda _a, _r, _w: AmountTotals(
            source=src, sent={}, received={}, usd_estimate=None
        ),
        related_accounts=lambda _a, _r, _w: RelatedAccounts(
            source=src, relationships=[], total_paths=0, truncated=False
        ),
        reasons=lambda _e, *, velocity_rule_hits: [
            Reason(
                reason_code="HIGH_OUT_DEGREE",
                label="test",
                description="Mô tả yếu tố",
                merged=1,
                value="1",
                direction="increase",
                shap=0.5,
                features=("from_out_degree",),
                is_rule=False,
            )
        ],
    )
    records: list[SpanRecord] = []
    with collecting_spans(records.append):
        investigate(
            ALERT,
            explanation(OUT),
            (),
            END,
            tools=fake_tools,
            llm=ObservedLLM(DisabledLLM()),
        )

    root = next(r for r in records if r.parent_id is None)
    assert root.name == "investigator.run"
    assert root.fields["alert_id"] == ALERT.alert_id
    children = [r for r in records if r.parent_id == root.span_id]
    assert [(r.name, r.fields.get("tool")) for r in children] == [
        ("tool.call", "window"),
        ("tool.call", "account_summary"),
        ("tool.call", "amount_totals"),
        ("tool.call", "related_accounts"),
        ("tool.call", "reasons"),
        ("investigator.wording", None),
    ]
    assert [c.fields.get("rows") for c in children[1:5]] == [3, 3, 3, 1]
    wording = children[-1]
    llm_children = [r for r in records if r.parent_id == wording.span_id]
    assert [r.name for r in llm_children] == ["llm.call"]
