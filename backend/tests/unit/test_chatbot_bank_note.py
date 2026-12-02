"""The 2A tools that give money, payment formats or currencies say so in `meta.note` when the
alerts of the range have no row in `bank_transaction` (the demo bank is not loaded). The
figures stay as they are. No database."""

from datetime import datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session

from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.models import BusinessClock
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, _ = REPLAY_DAYS
NOTE = t.BANK_NOT_LOADED
ALERT = q.AlertFact(
    alert_id="A1",
    account_id="acct-1",
    file_day=D7,
    flag=None,
    score=0.5,
    threshold=0.05,
    model_version="aml-1/r04",
    rule_hits=("BURST_OUT",),
    txn_count=2,
    review_status="open",
    outcome=None,
)
TXN = q.TxnFact("A1", "ACH", "US Dollar", Decimal("10"), "US Dollar")
DAYS = (q.DayFact(D7, 1000, 0.1, False), q.DayFact(D8, 900, 0.1, False))


class _NoSession:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"session.{name} used")


NO_DB = cast(Session, _NoSession())
RANGE = {"start_date": "2022-09-07", "end_date": "2022-09-08", "calendar_mode": "file"}


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"txns": (), "bank": False, "asked": []}
    run = BusinessClock(run_id=RUN, offset_days=0, last_day=D8, is_current=True)
    monkeypatch.setattr(t, "current_run", lambda _s: run)
    monkeypatch.setattr(
        t,
        "read_facts",
        lambda _s, _r, _d, _u: q.Facts((ALERT,), state["txns"], DAYS),
    )
    monkeypatch.setattr(t, "read_explanations", lambda _s, _r, _d: {"A1": None})

    def bank_has_rows(_s: Any, days: Any, _until: datetime) -> bool:
        state["asked"].append(tuple(days))
        return bool(state["bank"])

    monkeypatch.setattr(t, "bank_has_rows", bank_has_rows)
    return state


CALLS = {
    "summary": lambda: t.get_aml_summary(NO_DB, **RANGE),
    "trends_day": lambda: t.get_aml_trends(NO_DB, **RANGE),
    "trends_format": lambda: t.get_aml_trends(
        NO_DB, group_by="payment_format", **RANGE
    ),
    "trends_currency": lambda: t.get_aml_trends(NO_DB, group_by="currency", **RANGE),
    "top_rules": lambda: t.get_top_flagged_rules(NO_DB, **RANGE),
    "breakdown": lambda: t.get_channel_and_currency_breakdown(NO_DB, **RANGE),
}


@pytest.mark.parametrize("name", sorted(CALLS))
def test_alerts_with_no_bank_row_get_the_note_and_the_same_figures(
    name: str, world: dict[str, Any]
) -> None:
    world["bank"] = True  # the same empty transactions, but the bank has rows elsewhere
    plain = CALLS[name]()
    world["bank"] = False
    noted = CALLS[name]()
    assert noted["status"] == plain["status"] == "ok"
    assert noted["data"] == plain["data"]
    assert noted["meta"]["note"] is not None and NOTE in noted["meta"]["note"]
    assert plain["meta"]["note"] is None or NOTE not in plain["meta"]["note"]
    assert world["asked"][-1] == (D7, D8)


@pytest.mark.parametrize("name", sorted(CALLS))
def test_transactions_read_mean_the_bank_is_loaded(
    name: str, world: dict[str, Any]
) -> None:
    world["txns"] = (TXN,)
    out = CALLS[name]()
    assert out["meta"]["note"] is None or NOTE not in out["meta"]["note"]
    assert world["asked"] == []  # no extra read when a transaction was found


def test_a_rule_trend_has_no_money_and_no_note(world: dict[str, Any]) -> None:
    out = t.get_aml_trends(NO_DB, group_by="velocity_rule", **RANGE)
    assert out["meta"]["note"] is None or NOTE not in out["meta"]["note"]
    assert world["asked"] == []


@pytest.mark.usefixtures("world")
def test_the_note_is_added_to_an_existing_one() -> None:
    out = t.get_aml_summary(NO_DB, payment_format="ACH", **RANGE)
    note = out["meta"]["note"]
    assert note.endswith(f" | {NOTE}") and note.count(" | ") == 1


def test_no_alert_means_no_note(
    world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(t, "read_facts", lambda _s, _r, _d, _u: q.Facts((), (), DAYS))
    out = t.get_aml_summary(NO_DB, **RANGE)
    assert out["meta"]["note"] is None or NOTE not in out["meta"]["note"]
    assert world["asked"] == []


def test_the_bank_statement_is_an_exists_over_the_days_up_to_until() -> None:
    sql = str(
        q.bank_rows_stmt((D7, D8), datetime(2022, 9, 9)).compile(
            dialect=create_engine("postgresql+psycopg://").dialect,
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "EXISTS" in sql and "FROM bank_transaction" in sql
    assert "bank_transaction.at >= '2022-09-07 00:00:00'" in sql
    assert "bank_transaction.at < '2022-09-09 00:00:00'" in sql
    early = str(
        q.bank_rows_stmt((D7,), datetime(2022, 9, 8, 6)).compile(
            dialect=create_engine("postgresql+psycopg://").dialect,
            compile_kwargs={"literal_binds": True},
        )
    )
    assert "bank_transaction.at < '2022-09-08 00:00:00'" in early  # the window's end
