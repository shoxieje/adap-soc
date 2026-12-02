"""`get_aml_summary`: the pure aggregation over stored rows, the queries it reads them with,
and the tool around both. No database: the rows are built here and the statements compiled."""

import re
from datetime import date, datetime
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlalchemy import create_engine
from sqlalchemy.sql import Select
from sqlmodel import Session

from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow, resolve_window
from app.models import BusinessClock
from ekyc.contracts.chatbot import (
    DateRange,
    RefusalData,
    SummaryData,
    ToolResponse,
)
from ekyc.risk.aml.fx import cached_fx, fx_sha256, to_usd
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, D10 = REPLAY_DAYS
OFFSET = 1544
FX = cached_fx()
FALLBACK = ("aml-1/r02", 0.05)
CLOCK = ClockSnapshot(
    run_id=RUN, offset_days=OFFSET, last_day=D9, replay_days=REPLAY_DAYS
)


def window(start: date = D7, end: date = D10) -> DayWindow:
    found = resolve_window(
        CLOCK, start.isoformat(), end.isoformat(), calendar_mode="file", source="x"
    )
    assert isinstance(found, DayWindow)
    return found


def alert(
    alert_id: str,
    day: date = D7,
    *,
    account: str | None = None,
    flag: str | None = None,
    score: float | None = 0.5,
    n: int = 1,
    status: str = "open",
    outcome: str | None = None,
    rules: tuple[str, ...] = (),
    model_version: str | None = "aml-1/r02",
    threshold: float | None = 0.0529,
) -> q.AlertFact:
    return q.AlertFact(
        alert_id=alert_id,
        account_id=account or f"acct-{alert_id}",
        file_day=day,
        flag=flag,
        score=None if flag == "CHECK_ERROR" else score,
        threshold=threshold,
        model_version=model_version,
        rule_hits=rules,
        txn_count=n,
        review_status=status,
        outcome=outcome,
    )


def txn(
    alert_id: str, amount: str, currency: str = "US Dollar", fmt: str = "ACH"
) -> q.TxnFact:
    return q.TxnFact(
        alert_id=alert_id,
        payment_format=fmt,
        currency=currency,
        amount_paid=Decimal(amount),
    )


def day(
    d: date, txns: int, psi: float | None = 0.01, flagged: bool = False
) -> q.DayFact:
    return q.DayFact(file_day=d, txn_count=txns, score_psi=psi, drift_flagged=flagged)


DAYS = (day(D7, 1000), day(D8, 2000), day(D9, 0))


def summarize(
    facts: q.Facts,
    *,
    win: DayWindow | None = None,
    payment_format: str | None = None,
    currency: str | None = None,
    review_status: str = "all",
) -> ToolResponse:
    w = win or window()
    return t.summarize(
        w,
        facts,
        asked=DateRange(start_date=w.shown_days[0], end_date=w.shown_days[-1]),
        payment_format=payment_format,
        currency=currency,
        review_status=review_status,
        fx=FX,
        fx_hash="f" * 64,
        fallback_model=FALLBACK,
    )


def data(answer: ToolResponse) -> SummaryData:
    assert answer.status == "ok", answer
    return SummaryData.model_validate(answer.data)


# ---- the aggregation --------------------------------------------------------------------


def test_played_days_with_no_alert_are_ok_with_zeros() -> None:
    out = data(summarize(q.Facts(alerts=(), txns=(), days=DAYS)))
    assert out.total_transactions_monitored == 3000
    assert out.total_alerts == out.flagged_transaction_count == 0
    assert out.alert_rate_pct == out.flagged_txn_rate_pct == 0.0
    assert out.unique_flagged_accounts == 0
    assert out.flagged_volume_by_currency == []
    assert out.flagged_volume_usd_estimate_fx_v1 == "0.00"
    assert out.risk_score_stats.avg_score is None
    assert out.risk_score_stats.max_score is None
    assert out.date_range.days_with_data == 3


def test_with_no_alert_the_model_and_threshold_come_from_the_registry() -> None:
    stats = data(summarize(q.Facts(alerts=(), txns=(), days=DAYS))).risk_score_stats
    assert (stats.model_version, stats.active_threshold) == FALLBACK


def test_check_error_alerts_count_apart_and_inside_the_total() -> None:
    facts = q.Facts(
        alerts=(alert("a"), alert("b", flag="CHECK_ERROR"), alert("c", D8)),
        txns=(),
        days=DAYS,
    )
    out = data(summarize(facts))
    assert out.total_alerts == 3
    assert out.check_error_alerts == 1


def test_scores_skip_check_errors_and_are_not_rounded() -> None:
    facts = q.Facts(
        alerts=(
            alert("a", score=0.1234567),
            alert("b", score=0.9),
            alert("c", flag="CHECK_ERROR", model_version="unavailable"),
        ),
        txns=(),
        days=DAYS,
    )
    stats = data(summarize(facts)).risk_score_stats
    assert stats.avg_score == pytest.approx((0.1234567 + 0.9) / 2, abs=0)
    assert stats.max_score == 0.9
    assert stats.model_version == "aml-1/r02"
    assert stats.active_threshold == 0.0529


def test_unique_flagged_accounts_are_distinct_across_days() -> None:
    facts = q.Facts(
        alerts=(
            alert("a", D7, account="X"),
            alert("b", D8, account="X"),
            alert("c", D9, account="Y"),
        ),
        txns=(),
        days=DAYS,
    )
    out = data(summarize(facts))
    assert out.total_alerts == 3
    assert out.unique_flagged_accounts == 2


def test_rates_follow_the_contract_formula() -> None:
    facts = q.Facts(alerts=(alert("a", n=7), alert("b", D8, n=3)), txns=(), days=DAYS)
    out = data(summarize(facts))
    assert out.flagged_transaction_count == 10
    assert out.alert_rate_pct == round(2 / 3000 * 100, 4)
    assert out.flagged_txn_rate_pct == round(10 / 3000 * 100, 4)


def test_a_rate_over_no_transaction_is_zero() -> None:
    facts = q.Facts(alerts=(alert("a", D9),), txns=(), days=(day(D9, 0),))
    out = data(summarize(facts, win=window(D9, D9)))
    assert out.total_transactions_monitored == 0
    assert out.alert_rate_pct == out.flagged_txn_rate_pct == 0.0


def test_money_is_kept_per_currency_and_never_added_across() -> None:
    facts = q.Facts(
        alerts=(alert("a", n=3), alert("b", n=1)),
        txns=(
            txn("a", "100.005", "US Dollar"),
            txn("a", "200.000", "Euro"),
            txn("a", "0.333333", "Bitcoin"),
            txn("b", "50", "US Dollar"),
        ),
        days=DAYS,
    )
    out = data(summarize(facts))
    rows = {r.currency: r for r in out.flagged_volume_by_currency}
    assert set(rows) == {"US Dollar", "Euro", "Bitcoin"}
    assert rows["US Dollar"].total_amount == "150.005"
    assert rows["US Dollar"].transaction_count == 2
    assert rows["Euro"].total_amount == "200.000"
    assert rows["Bitcoin"].total_amount == "0.333333"


def test_the_usd_estimate_is_to_usd_per_row_then_summed() -> None:
    rows = [("100.005", "US Dollar"), ("200.004", "Euro"), ("0.333333", "Bitcoin")]
    rows += [("19.995", "Euro")]
    facts = q.Facts(
        alerts=(alert("a", n=len(rows)),),
        txns=tuple(txn("a", amt, cur) for amt, cur in rows),
        days=DAYS,
    )
    out = data(summarize(facts))
    per_row = {cur: Decimal(0) for _, cur in rows}
    for amt, cur in rows:
        per_row[cur] += to_usd(Decimal(amt), cur, FX)
    got = {
        r.currency: r.amount_usd_estimate_fx_v1 for r in out.flagged_volume_by_currency
    }
    assert got == {cur: format(v, "f") for cur, v in per_row.items()}
    assert out.flagged_volume_usd_estimate_fx_v1 == format(sum(per_row.values()), "f")


def test_currency_rows_come_largest_estimate_first() -> None:
    facts = q.Facts(
        alerts=(alert("a", n=2),),
        txns=(
            txn("a", "1", "US Dollar"),
            txn("a", "1000", "US Dollar"),
            txn("a", "5", "Euro"),
        ),
        days=DAYS,
    )
    out = data(summarize(facts))
    assert [r.currency for r in out.flagged_volume_by_currency] == ["US Dollar", "Euro"]


def test_a_currency_fx_v1_lacks_is_an_error_not_a_crash() -> None:
    facts = q.Facts(alerts=(alert("a"),), txns=(txn("a", "10", "Doubloon"),), days=DAYS)
    answer = summarize(facts)
    assert answer.status == "error"
    assert "Doubloon" in RefusalData.model_validate(answer.data).error


def test_the_meta_says_the_usd_figures_are_estimates() -> None:
    meta = summarize(q.Facts(alerts=(), txns=(), days=DAYS)).meta
    assert meta.run_id == RUN
    assert meta.fx_version == "fx_v1"
    assert meta.usd_basis == "estimate"
    assert meta.fx_sha256 == "f" * 64
    assert meta.note is None


def test_review_status_breakdown_has_no_claimed_and_counts_every_alert() -> None:
    facts = q.Facts(
        alerts=(
            alert("a"),
            alert("b", status="in_review"),
            alert("c", status="decided", outcome="GREEN"),
            alert("d", status="decided", outcome="RED"),
            alert("e", status="decided", outcome="RED"),
        ),
        txns=(),
        days=DAYS,
    )
    out = data(summarize(facts))
    assert out.review_status_breakdown.model_dump() == {
        "open": 1,
        "in_review": 1,
        "decided": 3,
    }
    assert out.reviewer_outcome_breakdown.model_dump() == {
        "GREEN_dismiss": 1,
        "AMBER_watch": 0,
        "RED_lock": 2,
    }


def test_an_outcome_counts_only_for_a_decided_case() -> None:
    facts = q.Facts(
        alerts=(alert("a", status="in_review", outcome="AMBER"),), txns=(), days=DAYS
    )
    out = data(summarize(facts))
    assert out.reviewer_outcome_breakdown.model_dump() == {
        "GREEN_dismiss": 0,
        "AMBER_watch": 0,
        "RED_lock": 0,
    }


# ---- the filters: one alert set for every figure ----------------------------------------

MIXED = q.Facts(
    alerts=(
        alert("a", account="X", n=2, status="open"),
        alert("b", account="Y", n=2, status="decided", outcome="RED", score=0.9),
        alert("c", D8, account="X", n=1, status="in_review", score=0.2),
        alert("d", D8, account="Z", n=1, flag="CHECK_ERROR"),
    ),
    txns=(
        txn("a", "10", "US Dollar", "ACH"),
        txn("a", "20", "Euro", "Wire"),
        txn("b", "30", "Euro", "ACH"),
        txn("b", "40", "Euro", "ACH"),
        txn("c", "50", "US Dollar", "Wire"),
        txn("d", "60", "Yen", "Cash"),
    ),
    days=DAYS,
)


def test_a_payment_format_filter_keeps_one_alert_set_for_every_total() -> None:
    answer = summarize(MIXED, payment_format="ACH")
    out = data(answer)
    assert out.total_alerts == 2  # a, b
    assert out.unique_flagged_accounts == 2
    assert out.check_error_alerts == 0
    assert out.flagged_transaction_count == 3  # the ACH rows only
    assert sum(r.transaction_count for r in out.flagged_volume_by_currency) == 3
    assert {r.currency: r.total_amount for r in out.flagged_volume_by_currency} == {
        "Euro": "70",
        "US Dollar": "10",
    }
    assert sum(out.review_status_breakdown.model_dump().values()) == out.total_alerts
    assert out.reviewer_outcome_breakdown.RED_lock == 1
    assert out.risk_score_stats.max_score == 0.9
    assert out.total_transactions_monitored == 3000  # the denominator is not filtered
    assert answer.meta.note is not None
    assert "total_transactions_monitored" in answer.meta.note


def test_payment_format_and_currency_together_need_one_row_matching_both() -> None:
    out = data(summarize(MIXED, payment_format="Wire", currency="US Dollar"))
    assert out.total_alerts == 1  # c only: a's Wire row is in Euro
    assert out.flagged_transaction_count == 1
    assert [(r.currency, r.total_amount) for r in out.flagged_volume_by_currency] == [
        ("US Dollar", "50")
    ]
    assert out.review_status_breakdown.in_review == 1


def test_a_review_status_filter_narrows_every_count() -> None:
    answer = summarize(MIXED, review_status="decided")
    out = data(answer)
    assert out.total_alerts == 1
    assert out.flagged_transaction_count == 2
    assert out.review_status_breakdown.model_dump() == {
        "open": 0,
        "in_review": 0,
        "decided": 1,
    }
    assert [r.total_amount for r in out.flagged_volume_by_currency] == ["70"]
    assert answer.meta.note is not None


def test_filters_that_match_nothing_give_ok_zeros() -> None:
    out = data(summarize(MIXED, payment_format="Bitcoin"))
    assert out.total_alerts == 0
    assert out.flagged_volume_by_currency == []
    assert out.total_transactions_monitored == 3000


# ---- the queries ------------------------------------------------------------------------


def sql(stmt: Select[Any]) -> str:
    return str(stmt.compile(dialect=PG, compile_kwargs={"literal_binds": True}))


UNTIL = datetime(2022, 9, 10)
PG = create_engine(
    "postgresql+psycopg://"
).dialect  # compiles only, connects to nothing


@pytest.mark.parametrize(
    "stmt",
    [
        q.alerts_stmt(RUN, (D7, D8)),
        q.txns_stmt(RUN, (D7, D8), UNTIL),
        q.days_stmt(RUN, (D7, D8)),
    ],
    ids=["alerts", "txns", "days"],
)
def test_every_query_reads_the_current_run_and_the_days_asked(
    stmt: Select[Any],
) -> None:
    text = sql(stmt)
    assert re.search(r"\.run_id = 'run-now'", text), text
    assert "'2022-09-07 00:00:00'" in text and "'2022-09-08 00:00:00'" in text
    assert "'2022-09-09" not in text
    assert not re.search(r"alert\.transactions\b", text), text


def test_the_transaction_query_stops_at_what_the_bank_has_seen() -> None:
    text = sql(q.txns_stmt(RUN, (D7,), UNTIL))
    assert "bank_transaction.at < '2022-09-10 00:00:00'" in text
    assert re.search(
        r"txn_id = ANY \(CAST\(alert\.transaction_ids AS BIGINT\[\]\)\)", text
    )
    assert "payment_currency" in text and "amount_paid" in text


def test_the_alert_query_takes_the_newest_decision_like_alert_state_sql() -> None:
    text = sql(q.alerts_stmt(RUN, (D7,)))
    assert "coalesce(review_case.status, 'open')" in text
    assert "cardinality(alert.transaction_ids)" in text
    assert "ORDER BY decision.created_at DESC, decision.decision_id DESC" in text
    assert "LIMIT 1" in text


# ---- the tool ---------------------------------------------------------------------------


class _NoSession:
    """Fails on any use: a refused call reads nothing."""

    def __getattr__(self, name: str) -> Any:
        raise AssertionError(f"session.{name} used")


NO_DB = cast(Session, _NoSession())


def _run(last_day: date | None = D9) -> BusinessClock:
    return BusinessClock(
        run_id=RUN, offset_days=OFFSET, last_day=last_day, is_current=True
    )


@pytest.fixture
def no_db(monkeypatch: pytest.MonkeyPatch) -> list[tuple[Any, ...]]:
    reads: list[tuple[Any, ...]] = []

    def read_facts(_s: Any, run_id: str, days: Any, until: datetime) -> q.Facts:
        reads.append((run_id, days, until))
        return q.Facts(alerts=(alert("a", D8),), txns=(txn("a", "5"),), days=DAYS)

    monkeypatch.setattr(t, "current_run", lambda _s: _run())
    monkeypatch.setattr(t, "read_facts", read_facts)
    return reads


def test_the_tool_reads_the_played_days_up_to_what_the_bank_has_seen(
    no_db: list[tuple[Any, ...]],
) -> None:
    out = t.get_aml_summary(
        NO_DB,
        start_date="2022-09-01",
        end_date="2022-09-30",
        calendar_mode="file",
    )
    assert out["status"] == "ok"
    assert no_db == [(RUN, (D7, D8, D9), datetime(2022, 9, 10))]
    assert out["data"]["date_range"] == {
        "start_date": "2022-09-01",
        "end_date": "2022-09-30",
        "days_with_data": 3,
    }
    assert out["meta"]["fx_sha256"] == fx_sha256()
    assert out["meta"]["latency_ms"] >= 0
    ToolResponse.model_validate(out)
    SummaryData.model_validate(out["data"])


def test_the_business_calendar_is_the_default(no_db: list[tuple[Any, ...]]) -> None:
    shown = (D8.toordinal() + OFFSET, D8.toordinal() + OFFSET)
    start, end = (date.fromordinal(d).isoformat() for d in shown)
    out = t.get_aml_summary(NO_DB, start_date=start, end_date=end)
    assert out["status"] == "ok"
    assert no_db[0][1] == (D8,)
    assert out["meta"]["calendar_mode"] == "business"


@pytest.mark.parametrize(
    ("kwargs", "valid"),
    [
        ({"payment_format": "Swift"}, "ACH"),
        ({"currency": "Doubloon"}, "US Dollar"),
        ({"review_status": "claimed"}, "in_review"),
        ({"calendar_mode": "lunar"}, "business"),
    ],
)
def test_a_bad_choice_is_an_error_with_the_valid_values(
    no_db: list[tuple[Any, ...]], kwargs: dict[str, Any], valid: str
) -> None:
    out = t.get_aml_summary(
        NO_DB, start_date="2022-09-07", end_date="2022-09-07", **kwargs
    )
    assert out["status"] == "error"
    assert valid in (RefusalData.model_validate(out["data"]).valid_values or [])
    assert no_db == []


def test_choices_are_checked_before_dates(no_db: list[tuple[Any, ...]]) -> None:
    out = t.get_aml_summary(
        NO_DB, start_date="nope", end_date="2022-09-07", review_status="claimed"
    )
    assert "review_status" in out["data"]["error"]
    assert no_db == []


def test_a_window_with_no_played_day_is_empty(no_db: list[tuple[Any, ...]]) -> None:
    out = t.get_aml_summary(
        NO_DB,
        start_date="2022-09-10",
        end_date="2022-09-10",
        calendar_mode="file",
    )
    assert out["status"] == "empty"
    assert no_db == []


def test_no_current_run_is_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(t, "current_run", lambda _s: None)
    out = t.get_aml_summary(NO_DB, start_date="2022-09-07", end_date="2022-09-07")
    assert out["status"] == "empty"


@pytest.mark.usefixtures("no_db")
def test_an_unpriced_currency_in_the_data_is_the_error_wrapper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        t,
        "read_facts",
        lambda *_a: q.Facts(
            alerts=(alert("a"),), txns=(txn("a", "1", "Doubloon"),), days=DAYS
        ),
    )
    out = t.get_aml_summary(
        NO_DB,
        start_date="2022-09-07",
        end_date="2022-09-07",
        calendar_mode="file",
    )
    assert out["status"] == "error"
    ToolResponse.model_validate(out)
