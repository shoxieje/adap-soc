"""`get_aml_trends`: the day series, the grouped series, the period change. No database."""

from datetime import date
from decimal import Decimal
from typing import Any, cast

import pytest
from sqlmodel import Session

from app.chatbot import _analytics_sql as q
from app.chatbot import tools_analytics as t
from app.chatbot._common import ClockSnapshot, DayWindow, resolve_window
from app.models import BusinessClock
from ekyc.contracts.chatbot import (
    TREND_STABLE_BAND_PCT,
    DayTrendPoint,
    GroupTrendPoint,
    RefusalData,
    RuleTrendPoint,
    ToolResponse,
    TrendGroupBy,
    TrendsData,
)
from ekyc.risk.aml.fx import cached_fx, to_usd
from ekyc.risk.replay.clock import REPLAY_DAYS

RUN = "run-now"
D7, D8, D9, D10 = REPLAY_DAYS
FX = cached_fx()


def window(last_day: date = D9, start: date = D7, end: date = D10) -> DayWindow:
    clock = ClockSnapshot(
        run_id=RUN, offset_days=0, last_day=last_day, replay_days=REPLAY_DAYS
    )
    found = resolve_window(
        clock, start.isoformat(), end.isoformat(), calendar_mode="file", source="x"
    )
    assert isinstance(found, DayWindow)
    return found


def alert(
    alert_id: str,
    day: date,
    *,
    rules: tuple[str, ...] = (),
    n: int = 1,
    score: float | None = 0.5,
) -> q.AlertFact:
    return q.AlertFact(
        alert_id=alert_id,
        account_id=f"acct-{alert_id}",
        file_day=day,
        flag=None,
        score=score,
        threshold=0.05,
        model_version="aml-1/r02",
        rule_hits=rules,
        txn_count=n,
        review_status="open",
        outcome=None,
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


DAYS = (
    q.DayFact(D7, 1000, 0.01, False),
    q.DayFact(D8, 2000, 0.30, True),
    q.DayFact(D9, 4000, None, False),
)


def trend(
    facts: q.Facts,
    *,
    group_by: TrendGroupBy = "day",
    rule_id: str | None = None,
    payment_format: str | None = None,
    win: DayWindow | None = None,
) -> ToolResponse:
    return t.trend(
        win or window(),
        facts,
        group_by=group_by,
        rule_id=rule_id,
        payment_format=payment_format,
        fx=FX,
        fx_hash="f" * 64,
    )


def data(answer: ToolResponse) -> TrendsData:
    assert answer.status == "ok", answer
    return TrendsData.model_validate(answer.data)


def counts(out: TrendsData) -> list[int]:
    return [p.alert_count for p in out.series if not isinstance(p, GroupTrendPoint)]


# ---- group_by = day ---------------------------------------------------------------------


def test_the_day_series_has_every_played_day_and_only_those() -> None:
    out = data(trend(q.Facts(alerts=(), txns=(), days=DAYS)))
    assert [p.date for p in out.series] == [D7, D8, D9]
    assert all(isinstance(p, DayTrendPoint) for p in out.series)
    assert out.group_by == "day"


def test_a_day_point_carries_the_days_monitoring_and_its_alerts() -> None:
    facts = q.Facts(
        alerts=(alert("a", D8, n=3, score=0.2), alert("b", D8, n=2, score=0.6)),
        txns=(txn("a", "10"), txn("a", "20", "Euro"), txn("b", "5")),
        days=DAYS,
    )
    p = data(trend(facts)).series[1]
    assert isinstance(p, DayTrendPoint)
    assert (p.date, p.dimension_value, p.txn_count_monitored) == (D8, "ALL", 2000)
    assert (p.alert_count, p.flagged_transaction_count) == (2, 5)
    assert p.alert_rate_pct == round(2 / 2000 * 100, 4)
    assert p.flagged_txn_rate_pct == round(5 / 2000 * 100, 4)
    usd = to_usd(Decimal("10"), "US Dollar", FX) + to_usd(Decimal("20"), "Euro", FX)
    usd += to_usd(Decimal("5"), "US Dollar", FX)
    assert p.flagged_volume_usd_estimate_fx_v1 == format(usd, "f")
    assert p.avg_score == pytest.approx(0.4)
    assert (p.score_psi, p.drift_flagged) == (0.30, True)


def test_zero_zero_one_is_increasing_and_a_delta_after_zero_is_null() -> None:
    facts = q.Facts(alerts=(alert("a", D9),), txns=(), days=DAYS)
    out = data(trend(facts))
    assert counts(out) == [0, 0, 1]
    deltas = [
        p.alert_count_delta_pct_vs_prev_day
        for p in out.series
        if isinstance(p, DayTrendPoint)
    ]
    assert deltas == [None, None, None]
    pc = out.period_change_summary
    assert (pc.first_date, pc.last_date, pc.count_delta) == (D7, D9, 1)
    assert pc.count_delta_pct is None
    assert pc.trend_direction == "increasing"


def test_a_delta_is_against_the_day_before() -> None:
    facts = q.Facts(
        alerts=(
            alert("a", D7),
            alert("b", D7),
            alert("c", D8),
            alert("d", D9),
            alert("e", D9),
        ),
        txns=(),
        days=DAYS,
    )
    out = data(trend(facts))
    deltas = [
        p.alert_count_delta_pct_vs_prev_day
        for p in out.series
        if isinstance(p, DayTrendPoint)
    ]
    assert deltas == [None, -50.0, 100.0]
    assert out.period_change_summary.count_delta == 0
    assert out.period_change_summary.count_delta_pct == 0.0
    assert out.period_change_summary.trend_direction == "stable"


def test_all_zero_is_stable() -> None:
    pc = data(trend(q.Facts(alerts=(), txns=(), days=DAYS))).period_change_summary
    assert pc.trend_direction == "stable"
    assert pc.count_delta == 0
    assert pc.count_delta_pct is None
    assert pc.volume_delta_pct is None


@pytest.mark.parametrize(
    ("first", "last", "direction"),
    [
        (100, 105, "stable"),
        (100, 95, "stable"),
        (100, 106, "increasing"),
        (100, 94, "decreasing"),
    ],
)
def test_the_direction_band_is_the_contract_constant(
    first: int, last: int, direction: str
) -> None:
    assert TREND_STABLE_BAND_PCT == 5.0
    alerts = [alert(f"f{i}", D7) for i in range(first)] + [
        alert(f"l{i}", D9) for i in range(last)
    ]
    pc = data(
        trend(q.Facts(alerts=tuple(alerts), txns=(), days=DAYS))
    ).period_change_summary
    assert pc.trend_direction == direction


def test_one_day_is_insufficient_points() -> None:
    facts = q.Facts(alerts=(alert("a", D7),), txns=(), days=DAYS)
    pc = data(trend(facts, win=window(start=D7, end=D7))).period_change_summary
    assert pc.trend_direction == "insufficient_points"
    assert (pc.first_date, pc.last_date) == (D7, D7)


def test_the_volume_change_compares_the_usd_estimates() -> None:
    facts = q.Facts(
        alerts=(alert("a", D7), alert("b", D9)),
        txns=(txn("a", "100"), txn("b", "150")),
        days=DAYS,
    )
    assert data(trend(facts)).period_change_summary.volume_delta_pct == 50.0


# ---- group_by = velocity_rule, or a rule filter -----------------------------------------


def test_rule_points_count_the_alerts_that_hit_each_rule() -> None:
    facts = q.Facts(
        alerts=(
            alert("a", D7, rules=("RAPID_FAN_OUT", "BURST_OUT")),
            alert("b", D7, rules=("RAPID_FAN_OUT",)),
            alert("c", D8, rules=("BURST_OUT",)),
        ),
        txns=(),
        days=DAYS,
    )
    out = data(trend(facts, group_by="velocity_rule"))
    assert all(isinstance(p, RuleTrendPoint) for p in out.series)
    got = {
        (p.date, p.dimension_value): p.alert_count
        for p in out.series
        if isinstance(p, RuleTrendPoint)
    }
    assert got == {
        (D7, "BURST_OUT"): 1,
        (D7, "RAPID_FAN_OUT"): 2,
        (D8, "BURST_OUT"): 1,
        (D8, "RAPID_FAN_OUT"): 0,
        (D9, "BURST_OUT"): 0,
        (D9, "RAPID_FAN_OUT"): 0,
    }
    assert out.period_change_summary.volume_delta_pct is None


def test_a_rule_filter_on_the_day_series_gives_that_rule() -> None:
    facts = q.Facts(
        alerts=(alert("a", D7, rules=("PASS_THROUGH",)), alert("b", D7)),
        txns=(),
        days=DAYS,
    )
    out = data(trend(facts, rule_id="PASS_THROUGH"))
    assert [
        (p.dimension_value, p.alert_count)
        for p in out.series
        if isinstance(p, RuleTrendPoint)
    ] == [
        ("PASS_THROUGH", 1),
        ("PASS_THROUGH", 0),
        ("PASS_THROUGH", 0),
    ]


# ---- group_by = payment_format / currency, or a format filter ---------------------------

GROUPED = q.Facts(
    alerts=(alert("a", D7, n=3), alert("b", D7, n=1), alert("c", D8, n=1)),
    txns=(
        txn("a", "10", "US Dollar", "ACH"),
        txn("a", "20", "Euro", "Wire"),
        txn("a", "30", "Euro", "ACH"),
        txn("b", "40", "Euro", "Wire"),
        txn("c", "50", "US Dollar", "ACH"),
    ),
    days=DAYS,
)


def group_points(out: TrendsData) -> dict[tuple[date, str], GroupTrendPoint]:
    return {
        (p.date, p.dimension_value): p
        for p in out.series
        if isinstance(p, GroupTrendPoint)
    }


def test_payment_format_points_count_the_alerts_touching_each_format() -> None:
    out = data(trend(GROUPED, group_by="payment_format"))
    pts = group_points(out)
    assert len(pts) == len(out.series) == 6
    assert pts[(D7, "ACH")].alerts_touching_count == 1
    assert pts[(D7, "Wire")].alerts_touching_count == 2
    assert pts[(D7, "ACH")].flagged_transaction_count == 2
    assert pts[(D7, "ACH")].total_amount_paid is None
    assert pts[(D8, "Wire")].alerts_touching_count == 0
    assert pts[(D8, "Wire")].alerts_touching_delta_pct_vs_prev_day == -100.0


def test_currency_points_keep_the_exact_amount_per_currency() -> None:
    pts = group_points(data(trend(GROUPED, group_by="currency")))
    assert pts[(D7, "Euro")].total_amount_paid == "90"
    assert pts[(D7, "Euro")].alerts_touching_count == 2
    assert pts[(D7, "Euro")].flagged_transaction_count == 3
    assert pts[(D7, "US Dollar")].total_amount_paid == "10"
    assert pts[(D8, "Euro")].total_amount_paid == "0"


def test_a_format_filter_narrows_alerts_and_money_together() -> None:
    answer = trend(GROUPED, group_by="currency", payment_format="Wire")
    pts = group_points(data(answer))
    assert {k for k, p in pts.items() if p.alerts_touching_count} == {(D7, "Euro")}
    assert pts[(D7, "Euro")].total_amount_paid == "60"
    assert pts[(D7, "Euro")].alerts_touching_count == 2
    assert answer.meta.note is not None


def test_a_format_filter_on_the_day_series_gives_that_format() -> None:
    out = data(trend(GROUPED, payment_format="ACH"))
    assert [(p.date, p.dimension_value) for p in out.series] == [
        (D7, "ACH"),
        (D8, "ACH"),
        (D9, "ACH"),
    ]
    pts = group_points(out)
    assert pts[(D7, "ACH")].flagged_volume_usd_estimate_fx_v1 == format(
        to_usd(Decimal("10"), "US Dollar", FX) + to_usd(Decimal("30"), "Euro", FX), "f"
    )


def test_an_unpriced_currency_is_an_error() -> None:
    facts = q.Facts(
        alerts=(alert("a", D7),), txns=(txn("a", "1", "Doubloon"),), days=DAYS
    )
    answer = trend(facts)
    assert answer.status == "error"
    RefusalData.model_validate(answer.data)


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

    def read_facts(_s: Any, _run_id: str, days: Any, _until: Any) -> q.Facts:
        reads.append(days)
        return q.Facts(alerts=(alert("a", D8),), txns=(), days=DAYS)

    monkeypatch.setattr(t, "read_facts", read_facts)
    monkeypatch.setattr(t, "bank_has_rows", lambda _s, _d, _u: True)  # bank loaded
    return reads


def test_a_range_past_today_gives_only_the_played_days(no_db: list[Any]) -> None:
    out = t.get_aml_trends(NO_DB, start_date="2022-09-01", end_date="2022-09-30")
    assert out["status"] == "ok"
    assert no_db == [(D7, D8, D9)]
    assert [p["date"] for p in out["data"]["series"]] == [
        "2022-09-07",
        "2022-09-08",
        "2022-09-09",
    ]
    ToolResponse.model_validate(out)
    TrendsData.model_validate(out["data"])
    assert out["meta"]["usd_basis"] == "estimate"


@pytest.mark.parametrize(
    ("kwargs", "name"),
    [
        ({"group_by": "week"}, "group_by"),
        ({"rule_id": "T1"}, "rule_id"),
        ({"payment_format": "Swift"}, "payment_format"),
    ],
)
def test_a_bad_choice_is_an_error_before_any_read(
    no_db: list[Any], kwargs: dict[str, Any], name: str
) -> None:
    out = t.get_aml_trends(
        NO_DB, start_date="2022-09-07", end_date="2022-09-08", **kwargs
    )
    assert out["status"] == "error"
    assert name in out["data"]["error"]
    assert RefusalData.model_validate(out["data"]).valid_values
    assert no_db == []
