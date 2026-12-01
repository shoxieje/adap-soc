"""Module 2A analytics tools: `get_aml_summary`, `get_aml_trends`, `get_top_flagged_rules`,
`get_channel_and_currency_breakdown`, `get_aml_drift_and_network_overview`.

Each tool is three steps. `_common.resolve_window` checks the arguments (the fixed choices,
then the dates) and keeps the replay days the current run has played; `_analytics_sql.read_facts`
reads the stored rows of those days; a pure function (`summarize`, `trend`, `rank_rules`,
`breakdown`) computes every number from them. The LLM gets the numbers; it computes none. A `top_k` or a
flag is checked after the choices and the dates, so the same bad call gives the same error.

**The alert set.** One alert is one sending account on one file day (`window.py`), and
`CHECK_ERROR` alerts are inside every alert count. The filters pick one set of alerts, and every
figure of the answer reads that set:

- an alert is in the set when its review status matches (`review_status`) and, with a
  `payment_format` or `currency` filter, at least one of its flagged transactions matches both;
- the transaction figures (counts, money) read only the matching transactions of the set, the
  same rows: the flagged-transaction count is the number of rows the money adds up. Only when
  the bank holds no row of the range is it `cardinality(transaction_ids)`, and `meta.note`
  says the bank is not loaded (`_bank_noted`);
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

**Top rules.** A velocity rule counts the alerts whose `velocity_rule_hits` has it. One alert
can hit several rules, so the rules overlap: each share is of every alert in the range, and the
shares can add up past 100 %. A rule's money is every flagged transaction of its alerts: no
transaction carries its own rule bit (`rules.py` keeps them per alert). The SHAP reasons are
`ekyc.risk.aml.reasons.reasons` on each alert's stored explanation, as the alert screen shows
them (its own `k`): the rules' own reasons are left out (they are the first ranking), and a
reason counts once per alert, only when it raises the score (`direction = increase`); the
contract's row has no direction. An alert with no explanation (`CHECK_ERROR`) is skipped and
`meta.note` says how many. Shares of both rankings are of every alert in the range.

**Breakdown.** `total_flagged_transactions` counts the flagged transactions read from
`bank_transaction`, the rows each format and currency is cut from (`cardinality(transaction_ids)`
only when the bank holds none). A transaction has one format and one paying currency, so the transaction
counts do not overlap; an alert with transactions in two formats counts in both
(`alerts_touching_count`). Cross-currency: `payment_currency <> receiving_currency`. A
currency's share is of the US Dollar estimate of every flagged transaction, `top_k` or not. A
format's `label_vi` is the public label of its model column (`labels.LABELS`,
`payment_format_<flag>`) without its "Hình thức thanh toán: " prefix.

**Drift and network.** The drift days are the stored `drift_report` rows of the played days
(`flagged` as stored, against `PSI_FLAG_THRESHOLD`); an unset start or end is the first or the
last played day, and a played day with no report monitored nothing. The network is not filtered
by date: it is every open alert of the current run, read and clustered as the network screen
does (`app.aml_network.open_network_alerts`, `build_network`), with no holder names. A cluster
has several accounts when it has more than one alert account. Its money is the network's
float sum over the alerts' stored `transactions`, written to the cent and called approximate
in `meta.note`. A cluster id is an account id, passed through `format_cluster_id`
(`MASK_ACCOUNT_IDS`, on by the Lead's decision): masked as the case screen masks an id,
`mask_id_number` (`app/api/routes/cases.py`), the last 3 characters kept (AGENTS.md).
"""

import time
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from statistics import fmean
from typing import Any, Final, cast, get_args

from sqlmodel import Session

from app.aml_network import HUB, NetworkAlert, build_network, open_network_alerts
from app.api.routes.cases import mask_id_number
from app.bank import seen_for
from app.chatbot._analytics_sql import (
    AlertFact,
    DayFact,
    DriftFact,
    Facts,
    TxnFact,
    bank_has_rows,
    read_drift,
    read_explanations,
    read_facts,
)
from app.chatbot._common import (
    ClockSnapshot,
    DayWindow,
    ToolInputError,
    check_choice,
    elapsed_ms,
    parse_iso_date,
    refusal,
    resolve_window,
    snapshot_of,
)
from app.chatbot.tools_knowledge import list_aml_rules
from app.models import BusinessClock
from app.replay import current_run
from ekyc.contracts.alert import AlertExplanation
from ekyc.contracts.chatbot import (
    CALENDAR_MODES,
    SHARE_DECIMALS,
    TOP_CLUSTERS_DEFAULT,
    TOP_CLUSTERS_MAX,
    TOP_K_BREAKDOWN_DEFAULT,
    TOP_K_BREAKDOWN_MAX,
    TOP_K_RULES_DEFAULT,
    TOP_K_RULES_MAX,
    TREND_STABLE_BAND_PCT,
    BreakdownBy,
    BreakdownData,
    CalendarMode,
    ClusterSummary,
    CurrencyBreakdown,
    CurrencyVolume,
    DateRange,
    DayTrendPoint,
    DriftDay,
    DriftNetworkData,
    FormatBreakdown,
    GroupTrendPoint,
    NetworkSummary,
    PaymentFormat,
    PeriodChange,
    ReasonRanking,
    ReviewerOutcomeBreakdown,
    ReviewStatusBreakdown,
    ReviewStatusFilter,
    RiskScoreStats,
    RuleRanking,
    RuleTrendPoint,
    SummaryData,
    SummaryDateRange,
    ToolMeta,
    ToolResponse,
    TopRulesData,
    TrendDirection,
    TrendGroupBy,
    TrendsData,
    VelocityRule,
    alert_rate_pct,
    flagged_txn_rate_pct,
)
from ekyc.risk.aml.features import PAYMENT_FORMATS as FORMAT_FLAGS
from ekyc.risk.aml.fx import cached_fx, fx_sha256, to_usd
from ekyc.risk.aml.labels import LABELS
from ekyc.risk.aml.reasons import UnknownFeature, reasons
from ekyc.risk.drift.psi import PSI_FLAG_THRESHOLD
from ekyc.risk.replay.config import load_c1

SUMMARY_SOURCE: Final = (
    "postgres:business_clock,alert,review_case,decision,drift_report,bank_transaction"
)
TRENDS_SOURCE: Final = "postgres:business_clock,alert,drift_report,bank_transaction"
TOP_RULES_SOURCE: Final = (
    "postgres:business_clock,alert,bank_transaction; ekyc.risk.aml.reasons"
)
BREAKDOWN_SOURCE: Final = "postgres:business_clock,alert,bank_transaction"
DRIFT_NETWORK_SOURCE: Final = (
    "postgres:business_clock,drift_report,alert,review_case; app.aml_network"
)
TOP_CLUSTER_REASONS: Final = 3
MASK_ACCOUNT_IDS: Final = (
    True  # the Lead's decision: no full account id reaches the LLM
)
FX_VERSION: Final = "fx_v1"

PAYMENT_FORMATS: Final = get_args(PaymentFormat)
VELOCITY_RULES: Final = get_args(VelocityRule)
REVIEW_STATUS_FILTERS: Final = get_args(ReviewStatusFilter)
GROUP_BYS: Final = get_args(TrendGroupBy)
BREAKDOWN_BYS: Final = get_args(BreakdownBy)

_OUTCOME_FIELD: Final = {
    "GREEN": "GREEN_dismiss",
    "AMBER": "AMBER_watch",
    "RED": "RED_lock",
}
BANK_NOT_LOADED: Final = (
    "Dữ liệu giao dịch ngân hàng chưa được nạp cho khoảng ngày này; số tiền, kênh thanh "
    "toán và loại tiền chưa có."
)
_NETWORK_NOTE: Final = (
    "Phần mạng lưới không lọc theo ngày: mọi cảnh báo mở (hồ sơ chưa quyết định) của run "
    "hiện tại. Số tiền của cụm lấy từ alert.transactions (tối đa 50 giao dịch mỗi cảnh báo) "
    "qua app.aml_network, cộng bằng số thực: là ước tính xấp xỉ."
)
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
    flagged = len(txns) if facts.txns else sum(a.txn_count for a in alerts)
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
        facts = _read(session, window, run)
        answer = summarize(
            window,
            facts,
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
        answer = _bank_noted(answer, session, window, run, facts)
    return answer.with_latency(elapsed_ms(started)).as_dict()


def _opt(value: object) -> str | None:
    return None if value is None else str(value)


def _read(session: Session, window: DayWindow, run: BusinessClock | None) -> Facts:
    """The window's rows, transactions up to what the bank has seen of the same `run`."""
    return read_facts(
        session, window.clock.run_id, window.file_days, seen_for(run).until
    )


def _bank_noted(
    answer: ToolResponse,
    session: Session,
    window: DayWindow,
    run: BusinessClock | None,
    facts: Facts,
) -> ToolResponse:
    """`answer`, its `meta.note` saying the bank is not loaded when the range has alerts but
    `bank_transaction` has no row of its days (checked only when no transaction was read).
    The figures are not touched."""
    if answer.status != "ok" or not facts.alerts or facts.txns:
        return answer
    if bank_has_rows(session, window.file_days, seen_for(run).until):
        return answer
    note = answer.meta.note
    meta = ToolMeta.model_validate(
        {
            **answer.meta.model_dump(),
            "note": f"{note} | {BANK_NOT_LOADED}" if note else BANK_NOT_LOADED,
        }
    )
    return answer.model_copy(update={"meta": meta})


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
        facts = _read(session, window, run)
        answer = trend(
            window,
            facts,
            group_by=cast(TrendGroupBy, group_by),  # one of GROUP_BYS, checked
            rule_id=_opt(rule_id),
            payment_format=_opt(payment_format),
            fx=cached_fx(),
            fx_hash=_fx_hash(),
        )
        if group_by != "velocity_rule":  # a rule's trend has no money (decision 4)
            answer = _bank_noted(answer, session, window, run, facts)
    return answer.with_latency(elapsed_ms(started)).as_dict()


# ---- arguments a choice list does not cover ---------------------------------------------


def _top_k(value: object, *, high: int, name: str = "top_k") -> int:
    """`value` when it is a whole number in `[1, high]` (a bool is not a number here)."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= high:
        raise ToolInputError(f"{name} phải là số nguyên từ 1 đến {high}: {value!r}.")
    return value


def _flag(value: object, *, name: str) -> bool:
    if not isinstance(value, bool):
        raise ToolInputError(f"{name} phải là true hoặc false: {value!r}.")
    return value


def _share(part: int | Decimal, whole: int | Decimal) -> float:
    """part / whole × 100 to `SHARE_DECIMALS`; 0.0 over nothing."""
    if whole == 0:
        return 0.0
    return round(float(Decimal(part) / Decimal(whole) * 100), SHARE_DECIMALS)


def _checked_window(
    window: DayWindow | ToolResponse, check: Callable[[], object], source: str
) -> DayWindow | ToolResponse:
    """`window`, unless a choice or a date was wrong (that error comes first) or `check`
    raises on an argument `resolve_window` does not see (then that error)."""
    if isinstance(window, ToolResponse) and window.status == "error":
        return window
    try:
        check()
    except ToolInputError as bad:
        return bad.response(source)
    return window


# ---- get_top_flagged_rules --------------------------------------------------------------


@cache
def _reason_names() -> dict[str, str]:
    """A rule's or a reason code's name as the rule catalog (`list_aml_rules`) gives it."""
    rules = list_aml_rules("all")["data"]["rules"]
    return {r["rule_id"]: r["name_vi"] for r in rules}


def rank_rules(
    window: DayWindow,
    facts: Facts,
    explanations: Mapping[str, AlertExplanation | None] | None,
    *,
    top_k: int,
    fx: Mapping[str, Decimal],
    fx_hash: str,
) -> ToolResponse:
    """`get_top_flagged_rules`'s answer; `explanations` None leaves the SHAP reasons out."""
    alerts = facts.alerts
    by_alert = _by_alert(facts.txns)
    rules: list[tuple[int, int, RuleRanking]] = []
    try:
        for order, rule in enumerate(VELOCITY_RULES):
            hit = [a for a in alerts if rule in a.rule_hits]
            if not hit:
                continue
            usd = _usd((r for a in hit for r in by_alert[a.alert_id]), fx)
            rules.append(
                (
                    -len(hit),
                    order,
                    RuleRanking(
                        rule_id=rule,
                        label_vi=LABELS[rule].label,
                        alert_count=len(hit),
                        share_of_alerts_pct=_share(len(hit), len(alerts)),
                        avg_score=_avg(a.score for a in hit),
                        flagged_volume_usd_estimate_fx_v1=format(usd, "f"),
                    ),
                )
            )
    except UnpricedCurrencyError as unpriced:
        return unpriced.response(TOP_RULES_SOURCE)
    rules.sort(key=lambda r: r[:2])

    ranked: list[ReasonRanking] = []
    note = None
    if explanations is not None:
        try:
            ranked, skipped, errors = _rank_reasons(alerts, explanations)
        except UnknownFeature as unknown:
            return refusal(
                "error",
                f"Giải thích SHAP có cột chưa có nhãn: {unknown}",
                source=TOP_RULES_SOURCE,
            )
        if skipped:
            note = (
                f"Bỏ qua {skipped} cảnh báo không có giải thích SHAP "
                f"(CHECK_ERROR: {errors}) khi xếp hạng lý do."
            )
    data = TopRulesData(
        total_alerts_analyzed=len(alerts),
        velocity_rules_ranking=[r for *_, r in rules[:top_k]],
        shap_reasons_ranking=ranked[:top_k],
    )
    meta = window.meta(TOP_RULES_SOURCE, note=note)
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=_fx_meta(meta, fx_hash)
    )


def _rank_reasons(
    alerts: Sequence[AlertFact],
    explanations: Mapping[str, AlertExplanation | None],
) -> tuple[list[ReasonRanking], int, int]:
    """The reasons that raised the score, most alerts first; and the alerts skipped, of
    which `CHECK_ERROR`. Raises `UnknownFeature` on a column with no label."""
    shaps: dict[str, list[float]] = defaultdict(list)
    groups: dict[str, str] = {}
    skipped = errors = 0
    for a in alerts:
        explanation = explanations.get(a.alert_id)
        if explanation is None:
            skipped += 1
            errors += a.flag == "CHECK_ERROR"
            continue
        counted: set[str] = set()
        for r in reasons(explanation, velocity_rule_hits=a.rule_hits):
            if r.is_rule or r.direction != "increase" or r.reason_code in counted:
                continue
            counted.add(r.reason_code)
            shaps[r.reason_code].append(r.shap or 0.0)
            groups.setdefault(r.reason_code, LABELS[r.features[0]].group)
    names = _reason_names()
    rows = [
        ReasonRanking(
            reason_code=code,
            group=groups[code],
            label_vi=names[code],
            alert_count=len(values),
            share_of_alerts_pct=_share(len(values), len(alerts)),
            avg_positive_shap=round(fmean(values), 6),
        )
        for code, values in shaps.items()
    ]
    rows.sort(key=lambda r: (-r.alert_count, -r.avg_positive_shap, r.reason_code))
    return rows, skipped, errors


def get_top_flagged_rules(
    session: Session,
    start_date: object,
    end_date: object,
    calendar_mode: object = "business",
    include_shap_reasons: object = True,
    top_k: object = TOP_K_RULES_DEFAULT,
) -> dict[str, Any]:
    """The velocity rules and the SHAP reasons behind the alerts of the played days (2A)."""
    started = time.perf_counter()
    run = current_run(session)
    window = _checked_window(
        resolve_window(
            snapshot_of(run),
            start_date,
            end_date,
            calendar_mode=calendar_mode,
            source=TOP_RULES_SOURCE,
        ),
        lambda: (
            _top_k(top_k, high=TOP_K_RULES_MAX),
            _flag(include_shap_reasons, name="include_shap_reasons"),
        ),
        TOP_RULES_SOURCE,
    )
    if isinstance(window, ToolResponse):
        answer = window
    else:
        facts = _read(session, window, run)
        answer = rank_rules(
            window,
            facts,
            (
                read_explanations(session, window.clock.run_id, window.file_days)
                if include_shap_reasons
                else None
            ),
            top_k=cast(int, top_k),  # checked by _top_k
            fx=cached_fx(),
            fx_hash=_fx_hash(),
        )
        answer = _bank_noted(answer, session, window, run, facts)
    return answer.with_latency(elapsed_ms(started)).as_dict()


# ---- get_channel_and_currency_breakdown -------------------------------------------------

_FORMAT_PREFIX: Final = "Hình thức thanh toán: "


def _format_label(payment_format: str) -> str:
    """A format's Vietnamese name, from the public label of its model column."""
    label = LABELS[f"payment_format_{FORMAT_FLAGS[payment_format]}"].label
    return label.removeprefix(_FORMAT_PREFIX)


def breakdown(
    window: DayWindow,
    facts: Facts,
    *,
    breakdown_by: BreakdownBy,
    top_k: int,
    fx: Mapping[str, Decimal],
    fx_hash: str,
) -> ToolResponse:
    """`get_channel_and_currency_breakdown`'s answer from the stored rows of `window`'s days."""
    total = len(facts.txns) or sum(a.txn_count for a in facts.alerts)
    cross = sum(
        r.receiving_currency is not None and r.receiving_currency != r.currency
        for r in facts.txns
    )
    formats: list[FormatBreakdown] = []
    currencies: list[CurrencyBreakdown] = []
    try:
        if breakdown_by in ("both", "payment_format"):
            formats = _by_format(facts.txns, total, fx)[:top_k]
        if breakdown_by in ("both", "currency"):
            currencies = _by_currency(facts.txns, fx)[:top_k]
    except UnpricedCurrencyError as unpriced:
        return unpriced.response(BREAKDOWN_SOURCE)
    data = BreakdownData(
        total_flagged_transactions=total,
        cross_currency_transactions=cross,
        cross_currency_share_pct=_share(cross, total),
        by_payment_format=formats,
        by_currency=currencies,
    )
    meta = window.meta(BREAKDOWN_SOURCE)
    return ToolResponse(
        status="ok", data=data.model_dump(mode="json"), meta=_fx_meta(meta, fx_hash)
    )


def _by_format(
    txns: Sequence[TxnFact], total: int, fx: Mapping[str, Decimal]
) -> list[FormatBreakdown]:
    """One row a format, the most flagged transactions first."""
    groups: dict[str, list[TxnFact]] = defaultdict(list)
    for row in txns:
        groups[row.payment_format].append(row)
    rows = [
        FormatBreakdown(
            payment_format=cast(PaymentFormat, fmt),  # bank_transaction's seven formats
            label_vi=_format_label(fmt),
            alerts_touching_count=len({r.alert_id for r in group}),
            flagged_transaction_count=len(group),
            share_of_flagged_txns_pct=_share(len(group), total),
            flagged_volume_usd_estimate_fx_v1=format(_usd(group, fx), "f"),
        )
        for fmt, group in groups.items()
    ]
    rows.sort(key=lambda r: (-r.flagged_transaction_count, r.payment_format))
    return rows


def _by_currency(
    txns: Sequence[TxnFact], fx: Mapping[str, Decimal]
) -> list[CurrencyBreakdown]:
    """One row a paying currency, the largest estimate first; shares of the whole estimate."""
    groups: dict[str, list[TxnFact]] = defaultdict(list)
    for row in txns:
        groups[row.currency].append(row)
    usd = {cur: _usd(group, fx) for cur, group in groups.items()}
    whole = sum(usd.values(), Decimal("0.00"))
    rows = [
        CurrencyBreakdown(
            currency=cur,
            flagged_transaction_count=len(group),
            total_amount_paid_exact=format(
                sum((r.amount_paid for r in group), Decimal(0)), "f"
            ),
            amount_usd_estimate_fx_v1=format(usd[cur], "f"),
            share_of_volume_pct=_share(usd[cur], whole),
        )
        for cur, group in groups.items()
    ]
    rows.sort(key=lambda r: (-Decimal(r.amount_usd_estimate_fx_v1), r.currency))
    return rows


def get_channel_and_currency_breakdown(
    session: Session,
    start_date: object,
    end_date: object,
    calendar_mode: object = "business",
    breakdown_by: object = "both",
    top_k: object = TOP_K_BREAKDOWN_DEFAULT,
) -> dict[str, Any]:
    """The flagged transactions of the played days by payment format and currency (2A)."""
    started = time.perf_counter()
    run = current_run(session)
    window = _checked_window(
        resolve_window(
            snapshot_of(run),
            start_date,
            end_date,
            calendar_mode=calendar_mode,
            source=BREAKDOWN_SOURCE,
            choices={"breakdown_by": (breakdown_by, BREAKDOWN_BYS)},
        ),
        lambda: _top_k(top_k, high=TOP_K_BREAKDOWN_MAX),
        BREAKDOWN_SOURCE,
    )
    if isinstance(window, ToolResponse):
        answer = window
    else:
        facts = _read(session, window, run)
        answer = breakdown(
            window,
            facts,
            breakdown_by=cast(
                BreakdownBy, breakdown_by
            ),  # one of BREAKDOWN_BYS, checked
            top_k=cast(int, top_k),  # checked by _top_k
            fx=cached_fx(),
            fx_hash=_fx_hash(),
        )
        answer = _bank_noted(answer, session, window, run, facts)
    return answer.with_latency(elapsed_ms(started)).as_dict()


# ---- get_aml_drift_and_network_overview ------------------------------------------------


def drift_window(
    clock: ClockSnapshot | None,
    start: date | None,
    end: date | None,
    mode: CalendarMode,
    source: str,
) -> DayWindow | ToolResponse:
    """The played days from `start` to `end`; an unset end is the first or last played day."""
    if clock is None:
        return ToolResponse(
            status="empty",
            meta=ToolMeta(
                source=source,
                calendar_mode=mode,
                note="Chưa có phiên replay nào đang chạy.",
            ),
        )
    found = DayWindow(
        clock=clock,
        calendar_mode=mode,
        file_days=tuple(
            d
            for d in clock.played_days
            if (start is None or clock.shown(d, mode) >= start)
            and (end is None or clock.shown(d, mode) <= end)
        ),
    )
    if not found.file_days:
        return ToolResponse(
            status="empty",
            meta=found.meta(
                source,
                note=f"Không có ngày replay đã chạy nào trong khoảng đã hỏi (lịch {mode}).",
            ),
        )
    return found


def format_cluster_id(account_id: str) -> str:
    """The account id a cluster is named by, masked but its last 3 characters
    (`mask_id_number`) unless `MASK_ACCOUNT_IDS` is off."""
    return mask_id_number(account_id) if MASK_ACCOUNT_IDS else account_id


def _cents(amount: float) -> str:
    return format(Decimal(str(amount)).quantize(Decimal("0.01"), ROUND_HALF_UP), "f")


def overview(
    window: DayWindow,
    drift: Sequence[DriftFact],
    alerts: list[NetworkAlert],
    *,
    top_clusters: int,
    fx_hash: str,
) -> ToolResponse:
    """The drift days of `window` and the network of every open alert of the run."""
    stored = {d.file_day: d for d in drift}
    days = [
        stored.get(d, DriftFact(d, 0, 0, None, {}, False)) for d in window.file_days
    ]
    drift_days = [
        DriftDay(
            date=window.clock.shown(d.file_day, window.calendar_mode),
            txn_count=d.txn_count,
            alert_count=d.alert_count,
            alert_rate_pct=alert_rate_pct(d.alert_count, d.txn_count),
            score_psi=d.score_psi,
            feature_psi=d.feature_psi,
            flagged=d.flagged,
        )
        for d in days
    ]
    net = build_network(alerts, {})
    names = _reason_names()
    clusters = [
        ClusterSummary(
            cluster_id=format_cluster_id(c.id),
            max_score=c.score,
            alert_count=len(c.alerts),
            node_count=len(c.nodes),
            edge_count=len(c.edges),
            total_amount_usd_estimate_fx_v1=_cents(c.amount_usd),
            top_reason_codes=[r.code for r in c.reasons[:TOP_CLUSTER_REASONS]],
            top_reason_names_vi=[
                names.get(r.code, r.label) for r in c.reasons[:TOP_CLUSTER_REASONS]
            ],
        )
        for c in net.clusters[:top_clusters]
    ]
    data = DriftNetworkData(
        psi_threshold=PSI_FLAG_THRESHOLD,
        any_drift_flagged=any(d.flagged for d in drift_days),
        drift_days=drift_days,
        open_network_summary=NetworkSummary(
            open_alerts_total=net.alerts,
            cluster_count=len(net.clusters),
            multi_account_clusters=sum(
                1 for c in net.clusters if len({a.account_id for a in c.alerts}) > 1
            ),
            hub_exclusion_threshold=HUB,
            top_clusters=clusters,
        ),
    )
    return ToolResponse(
        status="ok",
        data=data.model_dump(mode="json"),
        meta=_fx_meta(window.meta(DRIFT_NETWORK_SOURCE, note=_NETWORK_NOTE), fx_hash),
    )


def get_aml_drift_and_network_overview(
    session: Session,
    start_date: object = None,
    end_date: object = None,
    calendar_mode: object = "business",
    top_clusters: object = TOP_CLUSTERS_DEFAULT,
) -> dict[str, Any]:
    """The drift reports of the played days and the open alerts as a network (2A)."""
    started = time.perf_counter()
    try:
        mode: CalendarMode = (
            "business"
            if check_choice(calendar_mode, name="calendar_mode", allowed=CALENDAR_MODES)
            == "business"
            else "file"
        )
        start = (
            None
            if start_date is None
            else parse_iso_date(start_date, name="start_date")
        )
        end = None if end_date is None else parse_iso_date(end_date, name="end_date")
        if start is not None and end is not None and start > end:
            raise ToolInputError(
                f"start_date ({start.isoformat()}) không được sau end_date ({end.isoformat()})."
            )
        clusters = _top_k(top_clusters, high=TOP_CLUSTERS_MAX, name="top_clusters")
    except ToolInputError as bad:
        answer = bad.response(DRIFT_NETWORK_SOURCE)
    else:
        run = current_run(session)
        window = drift_window(snapshot_of(run), start, end, mode, DRIFT_NETWORK_SOURCE)
        if isinstance(window, ToolResponse):
            answer = window
        else:
            answer = overview(
                window,
                read_drift(session, window.clock.run_id, window.file_days),
                # a window has a clock only when a run is current
                open_network_alerts(session, cast(BusinessClock, run)),
                top_clusters=clusters,
                fx_hash=_fx_hash(),
            )
    return answer.with_latency(elapsed_ms(started)).as_dict()
