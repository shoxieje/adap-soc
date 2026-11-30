"""`get_channel_and_currency_breakdown`: flagged transactions by payment format and currency.
No database."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlalchemy import create_engine
from sqlmodel import Session

from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow, resolve_window
from app.models import BusinessClock
from ekyc.contracts.chatbot import (
    SHARE_DECIMALS,
    TOP_K_BREAKDOWN_MAX,
    BreakdownBy,
    BreakdownData,
    RefusalData,
    ToolResponse,
)
from ekyc.risk.aml.features import PAYMENT_FORMATS
from ekyc.risk.aml.fx import cached_fx, to_usd
from ekyc.risk.aml.labels import LABELS
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, D10 = REPLAY_DAYS
FX = cached_fx()


def window() -> DayWindow:
    clock = ClockSnapshot(
        run_id=RUN, offset_days=0, last_day=D9, replay_days=REPLAY_DAYS
    )
    found = resolve_window(
        clock, "2022-09-07", "2022-09-10", calendar_mode="file", source="x"
    )
    assert isinstance(found, DayWindow)
    return found


def alert(alert_id: str, n: int, day: date = D7) -> q.AlertFact:
    return q.AlertFact(
        alert_id=alert_id,
        account_id=f"acct-{alert_id}",
        file_day=day,
        flag=None,
        score=0.5,
        threshold=0.05,
        model_version="aml-1/r02",
        rule_hits=(),
        txn_count=n,
        review_status="open",
        outcome=None,
    )


def txn(
    alert_id: str,
    amount: str,
    currency: str = "US Dollar",
    fmt: str = "ACH",
    received: str | None = None,
) -> q.TxnFact:
    return q.TxnFact(
        alert_id=alert_id,
        payment_format=fmt,
        currency=currency,
        amount_paid=Decimal(amount),
        receiving_currency=received or currency,
    )


FACTS = q.Facts(
    alerts=(alert("a", 3), alert("b", 2), alert("c", 1, D8)),
    txns=(
        txn("a", "100", "US Dollar", "ACH"),
        txn("a", "200", "Euro", "Wire", received="US Dollar"),
        txn("a", "300", "Euro", "ACH"),
        txn("b", "50", "Yen", "Wire", received="Euro"),
        txn("b", "0.5", "Bitcoin", "Bitcoin"),
        txn("c", "70", "US Dollar", "Cash"),
    ),
    days=(),
)


def breakdown(
    f: q.Facts = FACTS, *, by: BreakdownBy = "both", top_k: int = 7
) -> ToolResponse:
    return t.breakdown(
        window(), f, breakdown_by=by, top_k=top_k, fx=FX, fx_hash="f" * 64
    )


def data(answer: ToolResponse) -> BreakdownData:
    assert answer.status == "ok", answer
    return BreakdownData.model_validate(answer.data)


def test_totals_count_the_flagged_transactions_and_the_cross_currency_ones() -> None:
    out = data(breakdown())
    assert out.total_flagged_transactions == 6
    assert out.cross_currency_transactions == 2
    assert out.cross_currency_share_pct == round(2 / 6 * 100, SHARE_DECIMALS)


def test_an_alert_in_two_formats_counts_in_both() -> None:
    rows = {r.payment_format: r for r in data(breakdown()).by_payment_format}
    assert rows["ACH"].alerts_touching_count == 1  # a
    assert rows["Wire"].alerts_touching_count == 2  # a and b
    assert rows["ACH"].flagged_transaction_count == 2
    assert (
        sum(r.alerts_touching_count for r in rows.values()) > 3
    )  # 3 alerts, overlapping


def test_a_format_row_has_its_public_label_its_share_and_its_estimate() -> None:
    rows = {r.payment_format: r for r in data(breakdown()).by_payment_format}
    for fmt, row in rows.items():
        label = LABELS[f"payment_format_{PAYMENT_FORMATS[fmt]}"].label
        assert label.endswith(row.label_vi) and row.label_vi
    assert rows["ACH"].label_vi == "ACH (chuyển khoản tự động)"
    assert rows["Wire"].share_of_flagged_txns_pct == round(2 / 6 * 100, SHARE_DECIMALS)
    usd = to_usd(Decimal("200"), "Euro", FX) + to_usd(Decimal("50"), "Yen", FX)
    assert rows["Wire"].flagged_volume_usd_estimate_fx_v1 == format(usd, "f")


def test_formats_come_most_transactions_first() -> None:
    order = [r.payment_format for r in data(breakdown()).by_payment_format]
    assert order[:2] == ["ACH", "Wire"]
    assert set(order) == {"ACH", "Wire", "Bitcoin", "Cash"}


def test_currencies_keep_their_exact_amount_and_are_never_added_across() -> None:
    rows = {r.currency: r for r in data(breakdown()).by_currency}
    assert rows["Euro"].total_amount_paid_exact == "500"
    assert rows["US Dollar"].total_amount_paid_exact == "170"
    assert rows["Bitcoin"].total_amount_paid_exact == "0.5"
    assert rows["Euro"].flagged_transaction_count == 2
    assert rows["Euro"].amount_usd_estimate_fx_v1 == format(
        to_usd(Decimal("200"), "Euro", FX) + to_usd(Decimal("300"), "Euro", FX), "f"
    )


def test_currency_shares_are_of_the_usd_estimate_and_add_up_to_about_100() -> None:
    rows = data(breakdown()).by_currency
    total = sum(Decimal(r.amount_usd_estimate_fx_v1) for r in rows)
    for r in rows:
        expected = round(
            float(Decimal(r.amount_usd_estimate_fx_v1) / total * 100), SHARE_DECIMALS
        )
        assert r.share_of_volume_pct == expected
    assert (
        abs(sum(r.share_of_volume_pct for r in rows) - 100)
        <= len(rows) * 0.5 * 10**-SHARE_DECIMALS
    )
    assert [r.amount_usd_estimate_fx_v1 for r in rows] == sorted(
        (r.amount_usd_estimate_fx_v1 for r in rows), key=Decimal, reverse=True
    )


def test_breakdown_by_one_side_leaves_the_other_empty() -> None:
    out = data(breakdown(by="payment_format"))
    assert out.by_currency == [] and out.by_payment_format
    out = data(breakdown(by="currency"))
    assert out.by_payment_format == [] and out.by_currency


def test_top_k_keeps_the_first_rows_and_shares_stay_of_the_whole() -> None:
    whole = {r.currency: r.share_of_volume_pct for r in data(breakdown()).by_currency}
    out = data(breakdown(top_k=1))
    assert len(out.by_payment_format) == len(out.by_currency) == 1
    assert out.by_currency[0].share_of_volume_pct == whole[out.by_currency[0].currency]
    assert out.total_flagged_transactions == 6


def test_nothing_flagged_is_ok_with_zeros() -> None:
    out = data(breakdown(q.Facts(alerts=(), txns=(), days=())))
    assert out.total_flagged_transactions == out.cross_currency_transactions == 0
    assert out.cross_currency_share_pct == 0.0
    assert out.by_payment_format == []
    assert out.by_currency == []


def test_an_unpriced_currency_is_an_error() -> None:
    f = q.Facts(alerts=(alert("a", 1),), txns=(txn("a", "1", "Doubloon"),), days=())
    answer = breakdown(f)
    assert answer.status == "error"
    assert "Doubloon" in RefusalData.model_validate(answer.data).error


def test_the_meta_says_the_usd_figures_are_estimates() -> None:
    meta = breakdown().meta
    assert (meta.usd_basis, meta.fx_version, meta.fx_sha256) == (
        "estimate",
        "fx_v1",
        "f" * 64,
    )


# ---- the query --------------------------------------------------------------------------

PG = create_engine(
    "postgresql+psycopg://"
).dialect  # compiles only, connects to nothing


def test_the_transaction_query_reads_the_receiving_currency_within_what_was_seen() -> (
    None
):
    text = str(
        q.txns_stmt(RUN, (D7,), datetime(2022, 9, 8)).compile(
            dialect=PG, compile_kwargs={"literal_binds": True}
        )
    )
    assert "alert.run_id = 'run-now'" in text
    assert "bank_transaction.at < '2022-09-08 00:00:00'" in text
    assert "bank_transaction.receiving_currency" in text
    assert not re.search(r"alert\.transactions\b", text)


# ---- the tool ---------------------------------------------------------------------------


class _NoSession:
    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"session.{name} used")


NO_DB = cast(Session, _NoSession())


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> list[Any]:
    reads: list[Any] = []
    run = BusinessClock(run_id=RUN, offset_days=0, last_day=D9, is_current=True)
    monkeypatch.setattr(t, "current_run", lambda _s: run)

    def read_facts(_s: Any, _run: str, days: Any, _until: datetime) -> q.Facts:
        reads.append(days)
        return FACTS

    monkeypatch.setattr(t, "read_facts", read_facts)
    return reads


def test_the_tool_answers_the_contract(no_db: list[Any]) -> None:
    out = t.get_channel_and_currency_breakdown(
        NO_DB, start_date="2022-09-01", end_date="2022-09-30", calendar_mode="file"
    )
    assert out["status"] == "ok"
    assert no_db == [(D7, D8, D9)]
    ToolResponse.model_validate(out)
    BreakdownData.model_validate(out["data"])


@pytest.mark.parametrize(
    ("kwargs", "name"),
    [
        ({"breakdown_by": "channel"}, "breakdown_by"),
        ({"top_k": 0}, "top_k"),
        ({"top_k": TOP_K_BREAKDOWN_MAX + 1}, "top_k"),
        ({"top_k": True}, "top_k"),
        ({"top_k": "7"}, "top_k"),
    ],
)
def test_a_bad_argument_is_an_error_before_any_read(
    no_db: list[Any], kwargs: dict[str, Any], name: str
) -> None:
    out = t.get_channel_and_currency_breakdown(
        NO_DB, start_date="2022-09-07", end_date="2022-09-08", **kwargs
    )
    assert out["status"] == "error"
    assert name in RefusalData.model_validate(out["data"]).error
    assert no_db == []


def test_a_bad_breakdown_by_lists_the_valid_values(no_db: list[Any]) -> None:
    out = t.get_channel_and_currency_breakdown(
        NO_DB, start_date="2022-09-07", end_date="2022-09-08", breakdown_by="x"
    )
    assert out["data"]["valid_values"] == ["both", "payment_format", "currency"]
    assert no_db == []
