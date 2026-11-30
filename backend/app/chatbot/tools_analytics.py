"""Module 2A analytics tools: `get_aml_summary` and `get_aml_trends`.

Each tool is three steps. `_common.resolve_window` checks the arguments (the fixed choices,
then the dates) and keeps the replay days the current run has played; `_analytics_sql.read_facts`
reads the stored rows of those days; a pure function (`summarize`, `trend`) computes every
number from them. The LLM gets the numbers; it computes none.

**The alert set.** One alert is one sending account on one file day (`window.py`), and
`CHECK_ERROR` alerts are inside every alert count. The filters pick one set of alerts, and every
figure of the answer reads that set:

- an alert is in the set when its review status matches (`review_status`) and, with a
  `payment_format` or `currency` filter, at least one of its flagged transactions matches both;
- the transaction figures (counts, money) read only the matching transactions of the set;
  with no transaction filter, the flagged-transaction count is `cardinality(transaction_ids)`;
- the monitored total (`drift_report.txn_count`, the rates' denominator) cannot be filtered:
  it stays whole, and `meta.note` says so whenever a filter is set.

**Outcomes.** `reviewer_outcome_breakdown` counts the newest decision of each decided case
(ordered as `ALERT_STATE_SQL` in `app/bank.py`). A case is decided once and stays so
(`app/stores/cases.py`), so the outcomes add up to `review_status_breakdown.decided`.

**Money.** Per currency, the exact sum of `amount_paid` in that currency (Decimal, never added
across currencies). The US Dollar figure is an estimate (D-049): each transaction goes through
`ekyc.risk.aml.fx.to_usd`, which rounds it half-up to the cent, and the rounded cents are added.
So a total is the sum of rounded rows, not a rounded sum. A currency `fx_v1` lacks is an
`error` answer, never a crash.

**Trends.** A delta is against the previous played day; after a day at zero it is null.
`trend_direction` compares the first and last day: within `TREND_STABLE_BAND_PCT` (5 %, the
contract mock's band, pending sign-off) it is stable; from zero to more is increasing, zero to
zero stable; one day is `insufficient_points`.
"""

import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from decimal import Decimal
from functools import cache
from statistics import fmean
from typing import Any, Final, cast, get_args

from sqlmodel import Session

from app.bank import seen_for
from app.chatbot._analytics_sql import AlertFact, DayFact, Facts, TxnFact, read_facts
from app.chatbot._common import (
    DayWindow,
    elapsed_ms,
    parse_iso_date,
    refusal,
    resolve_window,
    snapshot_of,
)
from app.models import BusinessClock
from app.replay import current_run
from ekyc.contracts.chatbot import (
    SHARE_DECIMALS,
    TREND_STABLE_BAND_PCT,
    CurrencyVolume,
    DateRange,
    DayTrendPoint,
    GroupTrendPoint,
    PaymentFormat,
    PeriodChange,
    ReviewerOutcomeBreakdown,
    ReviewStatusBreakdown,
    ReviewStatusFilter,
    RiskScoreStats,
    RuleTrendPoint,
    SummaryData,
    SummaryDateRange,
    ToolMeta,
    ToolResponse,
    TrendDirection,
    TrendGroupBy,
    TrendsData,
    VelocityRule,
    alert_rate_pct,
    flagged_txn_rate_pct,
)
from ekyc.risk.aml.fx import cached_fx, fx_sha256, to_usd
from ekyc.risk.replay.config import load_c1

SUMMARY_SOURCE: Final = (
    "postgres:business_clock,alert,review_case,decision,drift_report,bank_transaction"
)
TRENDS_SOURCE: Final = "postgres:business_clock,alert,drift_report,bank_transaction"
FX_VERSION: Final = "fx_v1"

PAYMENT_FORMATS: Final = get_args(PaymentFormat)
VELOCITY_RULES: Final = get_args(VelocityRule)
REVIEW_STATUS_FILTERS: Final = get_args(ReviewStatusFilter)
GROUP_BYS: Final = get_args(TrendGroupBy)

_OUTCOME_FIELD: Final = {
    "GREEN": "GREEN_dismiss",
    "AMBER": "AMBER_watch",
    "RED": "RED_lock",
}
_UNFILTERED_DENOMINATOR: Final = (
    "Bộ lọc áp cho cảnh báo, giao dịch bị gắn cờ và mọi breakdown; tổng giao dịch đã giám "
    "sát (total_transactions_monitored / txn_count_monitored, mẫu số của các tỷ lệ) không "
    "lọc được nên vẫn là toàn bộ giao dịch của ngày, và tỷ lệ là phần của tổng đó."
)


class UnpricedCurrencyError(ValueError):
    """A flagged transaction's currency is not in `fx_v1`: no estimate can be given."""

    def __init__(self, currency: str) -> None:
        super().__init__(currency)
        self.currency = currency

    def response(self, source: str) -> ToolResponse:
        return refusal(
            "error",
            f"Loại tiền {self.currency!r} của giao dịch bị gắn cờ không có trong bảng tỷ "
            f"giá {FX_VERSION}; không ước tính được USD.",
            source=source,
        )


@cache
def _fx_hash() -> str:
    return fx_sha256()


def _usd(rows: Iterable[TxnFact], fx: Mapping[str, Decimal]) -> Decimal:
    """The rows' US Dollar estimate: each row to the cent (`to_usd`), then added."""
    total = Decimal("0.00")
    for row in rows:
        try:
            total += to_usd(row.amount_paid, row.currency, fx)
        except ValueError:
            raise UnpricedCurrencyError(row.currency) from None
    return total


def _fx_meta(meta: ToolMeta, fx_hash: str) -> ToolMeta:
    return ToolMeta.model_validate(
        {
            **meta.model_dump(),
            "fx_version": FX_VERSION,
            "usd_basis": "estimate",
            "fx_sha256": fx_hash,
        }
    )


def _avg(scores: Iterable[float | None]) -> float | None:
    known = [s for s in scores if s is not None]
    return fmean(known) if known else None


def _pct_change(old: float | Decimal, new: float | Decimal) -> float | None:
    """(new − old) / old × 100 to `SHARE_DECIMALS`; null from zero."""
    if old == 0:
        return None
    return round(
        float((Decimal(new) - Decimal(old)) / Decimal(old) * 100), SHARE_DECIMALS
    )


def _by_alert(txns: Iterable[TxnFact]) -> dict[str, list[TxnFact]]:
    found: dict[str, list[TxnFact]] = defaultdict(list)
    for row in txns:
        found[row.alert_id].append(row)
    return found


def _days(window: DayWindow, facts: Facts) -> dict[date, DayFact]:
    """Each played day's monitoring; a day `drift_report` lacks monitored nothing."""
    stored = {d.file_day: d for d in facts.days}
    return {d: stored.get(d, DayFact(d, 0, None, False)) for d in window.file_days}


# ---- get_aml_summary --------------------------------------------------------------------


def summarize(
    window: DayWindow,
    facts: Facts,
    *,
    asked: DateRange,
    payment_format: str | None,
    currency: str | None,
    review_status: str,
    fx: Mapping[str, Decimal],
    fx_hash: str,
    fallback_model: tuple[str, float | None],
) -> ToolResponse:
    """`get_aml_summary`'s answer from the stored rows of `window`'s days.

    `fallback_model` (the registry's model and threshold, `load_c1`) stands in when the set
    has no scored alert to read them from.
    """
    txn_filtered = payment_format is not None or currency is not None

    def matches(row: TxnFact) -> bool:
        return (payment_format is None or row.payment_format == payment_format) and (
            currency is None or row.currency == currency
        )

    by_alert = _by_alert(facts.txns)
    alerts = [
        a
        for a in facts.alerts
        if (review_status == "all" or a.review_status == review_status)
        and (not txn_filtered or any(matches(r) for r in by_alert[a.alert_id]))
    ]
    txns = [r for a in alerts for r in by_alert[a.alert_id] if matches(r)]
    flagged = len(txns) if txn_filtered else sum(a.txn_count for a in alerts)
    monitored = sum(d.txn_count for d in _days(window, facts).values())

    try:
        volumes = _currency_volumes(txns, fx)
    except UnpricedCurrencyError as unpriced:
        return unpriced.response(SUMMARY_SOURCE)

    statuses = dict.fromkeys(ReviewStatusBreakdown.model_fields, 0)
    outcomes = dict.fromkeys(ReviewerOutcomeBreakdown.model_fields, 0)
    for a in alerts:
        statuses[a.review_status] += 1
        if a.review_status == "decided" and a.outcome in _OUTCOME_FIELD:
            outcomes[_OUTCOME_FIELD[a.outcome]] += 1

    scored = [a for a in alerts if a.flag != "CHECK_ERROR"]
    latest = max(scored, key=lambda a: (a.file_day, a.alert_id), default=None)
    model_version, threshold = (
        (latest.model_version or fallback_model[0], latest.threshold)
        if latest is not None
        else fallback_model
    )
    data = SummaryData(
        date_range=SummaryDateRange(
            start_date=asked.start_date,
            end_date=asked.end_date,
            days_with_data=len(window.file_days),
        ),
        total_transactions_monitored=monitored,
        total_alerts=len(alerts),
        flagged_transaction_count=flagged,
        alert_rate_pct=alert_rate_pct(len(alerts), monitored),
        flagged_txn_rate_pct=flagged_txn_rate_pct(flagged, monitored),
        check_error_alerts=sum(a.flag == "CHECK_ERROR" for a in alerts),
        unique_flagged_accounts=len({a.account_id for a in alerts}),
        risk_score_stats=RiskScoreStats(
            model_version=model_version,
            active_threshold=threshold,
            avg_score=_avg(a.score for a in alerts),
            max_score=max(
                (a.score for a in alerts if a.score is not None), default=None
            ),
        ),
        flagged_volume_usd_estimate_fx_v1=format(
            sum(
                (Decimal(v.amount_usd_estimate_fx_v1) for v in volumes), Decimal("0.00")
            ),
            "f",
        ),
        flagged_volume_by_currency=volumes,
        review_status_breakdown=ReviewStatusBreakdown.model_validate(statuses),
        reviewer_outcome_breakdown=ReviewerOutcomeBreakdown.model_validate(outcomes),
    )
    filtered = txn_filtered or review_status != "all"
    meta = window.meta(
        SUMMARY_SOURCE, note=_UNFILTERED_DENOMINATOR if filtered else None
    )
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=_fx_meta(meta, fx_hash)
    )


def _currency_volumes(
    txns: Sequence[TxnFact], fx: Mapping[str, Decimal]
) -> list[CurrencyVolume]:
    """One row a currency: exact total, count, estimate; the largest estimate first."""
    groups: dict[str, list[TxnFact]] = defaultdict(list)
    for row in txns:
        groups[row.currency].append(row)
    rows = [(cur, rows, _usd(rows, fx)) for cur, rows in groups.items()]
    rows.sort(key=lambda r: (-r[2], r[0]))
    return [
        CurrencyVolume(
            currency=cur,
            transaction_count=len(group),
            total_amount=format(sum((r.amount_paid for r in group), Decimal(0)), "f"),
            amount_usd_estimate_fx_v1=format(usd, "f"),
        )
        for cur, group, usd in rows
    ]


def get_aml_summary(
    session: Session,
    start_date: object,
    end_date: object,
    calendar_mode: object = "business",
    payment_format: object = None,
    currency: object = None,
    review_status: object = "all",
) -> dict[str, Any]:
    """Alerts, flagged transactions and money of the played days in a range (2A)."""
    started = time.perf_counter()
    run = current_run(session)
    choices: dict[str, tuple[object, Sequence[str]]] = {}
    if payment_format is not None:
        choices["payment_format"] = (payment_format, PAYMENT_FORMATS)
    if currency is not None:
        choices["currency"] = (currency, sorted(cached_fx()))
    choices["review_status"] = (review_status, REVIEW_STATUS_FILTERS)
    window = resolve_window(
        snapshot_of(run),
        start_date,
        end_date,
        calendar_mode=calendar_mode,
        source=SUMMARY_SOURCE,
        choices=choices,
    )
    if isinstance(window, ToolResponse):
        answer = window
    else:
        c1 = load_c1()
        answer = summarize(
            window,
            _read(session, window, run),
            asked=DateRange(
                start_date=parse_iso_date(start_date, name="start_date"),
                end_date=parse_iso_date(end_date, name="end_date"),
            ),
            payment_format=_opt(payment_format),
            currency=_opt(currency),
            review_status=str(review_status),
            fx=cached_fx(),
            fx_hash=_fx_hash(),
            fallback_model=(c1.run, c1.threshold),
        )
    return answer.with_latency(elapsed_ms(started)).as_dict()


def _opt(value: object) -> str | None:
    return None if value is None else str(value)


def _read(session: Session, window: DayWindow, run: BusinessClock | None) -> Facts:
    """The window's rows, transactions up to what the bank has seen of the same `run`."""
    return read_facts(
        session, window.clock.run_id, window.file_days, seen_for(run).until
    )


# ---- get_aml_trends ---------------------------------------------------------------------


def _direction(first: int, last: int, pct: float | None, points: int) -> TrendDirection:
    if points < 2:
        return "insufficient_points"
    if pct is None:  # from zero
        return "increasing" if last > first else "stable"
    if abs(pct) <= TREND_STABLE_BAND_PCT:
        return "stable"
    return "increasing" if pct > 0 else "decreasing"


def trend(
    window: DayWindow,
    facts: Facts,
    *,
    group_by: TrendGroupBy,
    rule_id: str | None,
    payment_format: str | None,
    fx: Mapping[str, Decimal],
    fx_hash: str,
) -> ToolResponse:
    """`get_aml_trends`'s answer from the stored rows of `window`'s days.

    The point shape follows the call: `velocity_rule`, or `day` with a `rule_id` filter, gives
    `RuleTrendPoint`s; `payment_format` and `currency`, or `day` with a `payment_format`
    filter, give `GroupTrendPoint`s; `day` alone gives `DayTrendPoint`s. A grouped series has
    a row for each played day of each group seen in the window (and the filtered value).
    """
    by_alert = _by_alert(facts.txns)

    def kept(a: AlertFact) -> list[TxnFact]:
        rows = by_alert[a.alert_id]
        return [
            r
            for r in rows
            if payment_format is None or r.payment_format == payment_format
        ]

    alerts = [
        a
        for a in facts.alerts
        if (rule_id is None or rule_id in a.rule_hits)
        and (payment_format is None or kept(a))
    ]
    on_day: dict[date, list[AlertFact]] = {d: [] for d in window.file_days}
    for a in alerts:
        on_day[a.file_day].append(a)
    days = _days(window, facts)
    shown = dict(zip(window.file_days, window.shown_days, strict=True))

    try:
        if group_by == "velocity_rule" or (
            group_by == "day" and rule_id is not None and payment_format is None
        ):
            series, counts, volumes = _rule_series(on_day, days, shown, rule_id)
        elif group_by == "day" and payment_format is None:
            series, counts, volumes = _day_series(on_day, days, shown, kept, fx)
        else:
            key = "currency" if group_by == "currency" else "payment_format"
            series, counts, volumes = _group_series(
                on_day, days, shown, kept, fx, key=key, only=payment_format
            )
    except UnpricedCurrencyError as unpriced:
        return unpriced.response(TRENDS_SOURCE)

    first, last = window.file_days[0], window.file_days[-1]
    pct = _pct_change(counts[first], counts[last])
    data = TrendsData(
        group_by=group_by,
        series=series,
        period_change_summary=PeriodChange(
            first_date=shown[first],
            last_date=shown[last],
            count_delta=counts[last] - counts[first],
            count_delta_pct=pct if len(window.file_days) > 1 else None,
            volume_delta_pct=(
                _pct_change(volumes[first], volumes[last])
                if volumes is not None and len(window.file_days) > 1
                else None
            ),
            trend_direction=_direction(
                counts[first], counts[last], pct, len(window.file_days)
            ),
        ),
    )
    filtered = rule_id is not None or payment_format is not None
    meta = window.meta(
        TRENDS_SOURCE, note=_UNFILTERED_DENOMINATOR if filtered else None
    )
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=_fx_meta(meta, fx_hash)
    )


_Series = tuple[
    list[DayTrendPoint | RuleTrendPoint | GroupTrendPoint],
    dict[date, int],
    dict[date, Decimal] | None,
]


def _day_series(
    on_day: Mapping[date, list[AlertFact]],
    days: Mapping[date, DayFact],
    shown: Mapping[date, date],
    kept: Callable[[AlertFact], list[TxnFact]],
    fx: Mapping[str, Decimal],
) -> _Series:
    series: list[DayTrendPoint | RuleTrendPoint | GroupTrendPoint] = []
    counts: dict[date, int] = {}
    volumes: dict[date, Decimal] = {}
    prev: int | None = None
    for d, alerts in on_day.items():
        monitored = days[d].txn_count
        flagged = sum(a.txn_count for a in alerts)
        usd = _usd((r for a in alerts for r in kept(a)), fx)
        series.append(
            DayTrendPoint(
                date=shown[d],
                dimension_value="ALL",
                txn_count_monitored=monitored,
                alert_count=len(alerts),
                flagged_transaction_count=flagged,
                alert_rate_pct=alert_rate_pct(len(alerts), monitored),
                flagged_txn_rate_pct=flagged_txn_rate_pct(flagged, monitored),
                flagged_volume_usd_estimate_fx_v1=format(usd, "f"),
                avg_score=_avg(a.score for a in alerts),
                score_psi=days[d].score_psi,
                drift_flagged=days[d].drift_flagged,
                alert_count_delta_pct_vs_prev_day=(
                    None if prev is None else _pct_change(prev, len(alerts))
                ),
            )
        )
        counts[d], volumes[d], prev = len(alerts), usd, len(alerts)
    return series, counts, volumes


def _rule_series(
    on_day: Mapping[date, list[AlertFact]],
    days: Mapping[date, DayFact],
    shown: Mapping[date, date],
    rule_id: str | None,
) -> _Series:
    seen = {r for alerts in on_day.values() for a in alerts for r in a.rule_hits}
    rules = [
        r for r in VELOCITY_RULES if (r == rule_id) or (rule_id is None and r in seen)
    ]
    series: list[DayTrendPoint | RuleTrendPoint | GroupTrendPoint] = []
    counts: dict[date, int] = {}
    prev: dict[str, int] = {}
    for d, alerts in on_day.items():
        monitored = days[d].txn_count
        for rule in rules:
            hit = [a for a in alerts if rule in a.rule_hits]
            series.append(
                RuleTrendPoint(
                    date=shown[d],
                    dimension_value=rule,
                    txn_count_monitored=monitored,
                    alert_count=len(hit),
                    alert_rate_pct=alert_rate_pct(len(hit), monitored),
                    avg_score=_avg(a.score for a in hit),
                    score_psi=days[d].score_psi,
                    drift_flagged=days[d].drift_flagged,
                    alert_count_delta_pct_vs_prev_day=(
                        _pct_change(prev[rule], len(hit)) if rule in prev else None
                    ),
                )
            )
            prev[rule] = len(hit)
        counts[d] = sum(any(r in a.rule_hits for r in rules) for a in alerts)
    return series, counts, None


def _group_series(
    on_day: Mapping[date, list[AlertFact]],
    days: Mapping[date, DayFact],
    shown: Mapping[date, date],
    kept: Callable[[AlertFact], list[TxnFact]],
    fx: Mapping[str, Decimal],
    *,
    key: str,
    only: str | None,
) -> _Series:
    def group_of(row: TxnFact) -> str:
        return row.currency if key == "currency" else row.payment_format

    groups = sorted(
        {group_of(r) for alerts in on_day.values() for a in alerts for r in kept(a)}
        | ({only} if only is not None and key == "payment_format" else set())
    )
    series: list[DayTrendPoint | RuleTrendPoint | GroupTrendPoint] = []
    counts: dict[date, int] = {}
    volumes: dict[date, Decimal] = {}
    prev: dict[str, int] = {}
    for d, alerts in on_day.items():
        monitored = days[d].txn_count
        for group in groups:
            touching = [a for a in alerts if any(group_of(r) == group for r in kept(a))]
            rows = [r for a in touching for r in kept(a) if group_of(r) == group]
            series.append(
                GroupTrendPoint(
                    date=shown[d],
                    dimension_value=group,
                    txn_count_monitored=monitored,
                    alerts_touching_count=len(touching),
                    flagged_transaction_count=len(rows),
                    total_amount_paid=(
                        format(sum((r.amount_paid for r in rows), Decimal(0)), "f")
                        if key == "currency"
                        else None
                    ),
                    flagged_volume_usd_estimate_fx_v1=format(_usd(rows, fx), "f"),
                    avg_score=_avg(a.score for a in touching),
                    score_psi=days[d].score_psi,
                    drift_flagged=days[d].drift_flagged,
                    alerts_touching_delta_pct_vs_prev_day=(
                        _pct_change(prev[group], len(touching))
                        if group in prev
                        else None
                    ),
                )
            )
            prev[group] = len(touching)
        counts[d] = sum(bool(kept(a)) for a in alerts)
        volumes[d] = _usd((r for a in alerts for r in kept(a)), fx)
    return series, counts, volumes


def get_aml_trends(
    session: Session,
    start_date: object,
    end_date: object,
    group_by: object = "day",
    calendar_mode: object = "business",
    rule_id: object = None,
    payment_format: object = None,
) -> dict[str, Any]:
    """Day-by-day alerts, flagged transactions and money of the played days, by group (2A)."""
    started = time.perf_counter()
    run = current_run(session)
    choices: dict[str, tuple[object, Sequence[str]]] = {
        "group_by": (group_by, GROUP_BYS)
    }
    if rule_id is not None:
        choices["rule_id"] = (rule_id, VELOCITY_RULES)
    if payment_format is not None:
        choices["payment_format"] = (payment_format, PAYMENT_FORMATS)
    window = resolve_window(
        snapshot_of(run),
        start_date,
        end_date,
        calendar_mode=calendar_mode,
        source=TRENDS_SOURCE,
        choices=choices,
    )
    if isinstance(window, ToolResponse):
        answer = window
    else:
        answer = trend(
            window,
            _read(session, window, run),
            group_by=cast(TrendGroupBy, group_by),  # one of GROUP_BYS, checked
            rule_id=_opt(rule_id),
            payment_format=_opt(payment_format),
            fx=cached_fx(),
            fx_hash=_fx_hash(),
        )
    return answer.with_latency(elapsed_ms(started)).as_dict()
