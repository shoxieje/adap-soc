"""The reviewer copilot's tools: every tool's arguments, its `data`, and the
`{status, data, meta}` answer around it. These models are the contract; nothing else
describes a tool's shape.

Only the standard library and pydantic are imported: both `app.chatbot` (the tools) and
`ekyc.agent` (the copilot) read this module (import-linter `contracts-leaf`). So the fixed
lists the code owns (the velocity rules, the payment formats, the case statuses) are written
here and a unit test holds them equal to the code's.

The decisions the models encode:

1. Review status is `open | in_review | decided`, the case lifecycle (`contracts/case.py`);
   an alert with no review case counts as `open` (`coalesce(c.status, 'open')`, the
   `ALERT_STATE_SQL` of `app/bank.py`). There is no `claimed`.
2. `alert_rate_pct` is `alert_count / total_transactions_monitored × 100`, rounded to
   `RATE_DECIMALS`, in every tool (`drift_report.alert_rate × 100`); `flagged_txn_rate_pct`
   is the same with the flagged transactions. Over no transaction a rate is 0.0, as the
   contract types it a number and its mock answers.
3. Every US Dollar figure is an estimate at `fx_v1` (D-049), named `*_usd_estimate_fx_v1`,
   and `meta.usd_basis` / `meta.fx_sha256` say so; a currency row keeps its exact amount
   beside the estimate.
4. No field the data cannot give: a velocity rule's trend has no flagged-transaction count
   and no volume (the rule bits are kept per alert, not per transaction); a payment format's
   or a currency's count is `alerts_touching_count`, as one alert touches several groups.
5. Money is the paying leg (`amount_paid`, `payment_currency`) of `bank_transaction` for the
   alert's `transaction_ids`, never `alert.transactions` (at most 50 rows an alert).
6. `unique_flagged_accounts` counts distinct `account_id`s over the whole range.
7. The network is not filtered by date: every open alert of the current run.
8. `meta` always carries every key, null when unset.
9. An error says why in `data.error`, and a bad choice lists `data.valid_values`
   (`RefusalData`); a glossary `not_found` may also point at the rule tool or at the terms
   citing the article or document asked for.
10. `role` has `error_flag`: `CHECK_ERROR` is the flag of an alert #12 could not score.
11. The network's money is the network screen's (`app.aml_network`): each alert's stored
    `transactions` (at most 50), added as floats, so it is approximate, unlike decision 5.
    A cluster's reasons carry their names from the rule catalog (`list_aml_rules`).
12. The legal tools read a tree of official texts from `legal-corpus-v1.json`. A provision's
    ref is `<doc_id>/D<article>[/K<clause>[/P<point>]]`. Legal links use these stable refs
    and page anchors in the official PDFs.
"""

from datetime import date
from typing import Any, Final, Literal, Self

from pydantic import BaseModel, ConfigDict, Field

# ---- shared values ----------------------------------------------------------------------

Status = Literal["ok", "empty", "not_found", "error"]
CalendarMode = Literal["business", "file"]
CALENDAR_MODES: Final[tuple[CalendarMode, ...]] = ("business", "file")
ReviewStatus = Literal["open", "in_review", "decided"]
REVIEW_STATUSES: Final[tuple[ReviewStatus, ...]] = ("open", "in_review", "decided")
ReviewStatusFilter = Literal["all", "open", "in_review", "decided"]
PaymentFormat = Literal[
    "ACH", "Bitcoin", "Cash", "Cheque", "Credit Card", "Reinvestment", "Wire"
]
VelocityRule = Literal["RAPID_FAN_OUT", "RAPID_FAN_IN", "BURST_OUT", "PASS_THROUGH"]
TrendGroupBy = Literal["day", "payment_format", "velocity_rule", "currency"]
BreakdownBy = Literal["both", "payment_format", "currency"]
TrendDirection = Literal["increasing", "decreasing", "stable", "insufficient_points"]
UsdBasis = Literal["estimate"]
Category = Literal["policy", "velocity", "drift", "network", "model_reason"]
CategoryFilter = Literal[
    "all", "policy", "velocity", "drift", "network", "model_reason"
]
CATEGORIES: Final[tuple[str, ...]] = (
    "all",
    "policy",
    "velocity",
    "drift",
    "network",
    "model_reason",
)
Role = Literal[
    "alert_trigger",
    "error_flag",
    "feature_and_evidence",
    "monitoring_flag",
    "network_grouping",
    "shap_reason_code",
]

RATE_DECIMALS: Final = 4  # alert_rate_pct, flagged_txn_rate_pct
SHARE_DECIMALS: Final = 2  # every share_*_pct and delta_pct
TREND_STABLE_BAND_PCT: Final = (
    5.0  # |change| at or under this is "stable" (the mock's band)
)
TOP_K_RULES_DEFAULT: Final = 5
TOP_K_RULES_MAX: Final = 20
TOP_K_BREAKDOWN_DEFAULT: Final = 7
TOP_K_BREAKDOWN_MAX: Final = 15
TOP_CLUSTERS_DEFAULT: Final = 5
TOP_CLUSTERS_MAX: Final = 10
LEGAL_SEARCH_LIMIT_DEFAULT: Final = 5
LEGAL_SEARCH_LIMIT_MAX: Final = 20

_RATE_HELP: Final = (
    "làm tròn {digits} chữ số thập phân; bằng 0.0 khi total_transactions_monitored = 0"
)
_USD_HELP: Final = (
    "Ước tính USD theo bảng tỷ giá cố định fx_v1 (D-049), chuỗi Decimal 2 chữ số"
)
_PAID_LEG: Final = (
    "lấy từ bank_transaction (chân trả: amount_paid, payment_currency) của transaction_ids "
    "của cảnh báo, không từ alert.transactions"
)
_TOUCHING_HELP: Final = (
    "số cảnh báo có ít nhất một giao dịch thuộc nhóm; các nhóm có thể chồng lấn"
)


def _rate(part: int, whole: int, digits: int) -> float:
    return 0.0 if whole == 0 else round(part / whole * 100, digits)


def alert_rate_pct(alert_count: int, total_transactions_monitored: int) -> float:
    """alert_count / total_transactions_monitored × 100, rounded to `RATE_DECIMALS`."""
    return _rate(alert_count, total_transactions_monitored, RATE_DECIMALS)


def flagged_txn_rate_pct(
    flagged_transaction_count: int, total_transactions_monitored: int
) -> float:
    """flagged_transaction_count / total_transactions_monitored × 100, `RATE_DECIMALS`."""
    return _rate(flagged_transaction_count, total_transactions_monitored, RATE_DECIMALS)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# ---- the answer every tool gives ------------------------------------------------------


class DateRange(_Model):
    start_date: date
    end_date: date


class ToolMeta(_Model):
    """A tool answer's `meta`, plus the US Dollar
    basis and the `fx_v1` table hash (decision 3)."""

    source: str = Field(min_length=1, description="Bảng PostgreSQL hoặc module đã đọc.")
    latency_ms: int = Field(default=0, ge=0)
    run_id: str | None = Field(
        default=None, description="business_clock.run_id hiện hành"
    )
    calendar_mode: CalendarMode | None = None
    fx_version: str | None = None
    usd_basis: UsdBasis | None = Field(
        default=None, description="'estimate' khi data có số USD ước tính (D-049)."
    )
    fx_sha256: str | None = Field(default=None, description="Mã băm SHA-256 của fx_v1.")
    available_date_range: DateRange | None = None
    note: str | None = None


class ToolResponse(_Model):
    """Every tool's answer: `{status, data, meta}`."""

    status: Status
    data: dict[str, Any] = Field(default_factory=dict)
    meta: ToolMeta

    def with_latency(self, ms: int) -> Self:
        meta = ToolMeta.model_validate({**self.meta.model_dump(), "latency_ms": ms})
        return self.model_copy(update={"meta": meta})

    def as_dict(self) -> dict[str, Any]:
        """The JSON the LLM layer reads: dates as ISO text, every `meta` key (decision 8)."""
        return {
            "status": self.status,
            "data": self.model_dump(mode="json", include={"data"})["data"],
            "meta": self.meta.model_dump(mode="json"),
        }


class RefusalData(_Model):
    """The `data` of an `error` or a `not_found` (decision 9). The tool and term hints come
    only from `lookup_banking_term`, `suggested_refs` only from the legal tools; each is null
    when there is nothing to suggest."""

    error: str = Field(description="Vì sao không có kết quả.")
    valid_values: list[str] | None = Field(
        default=None,
        description="Các giá trị hợp lệ, khi tham số sai hoặc mã không có.",
    )
    suggested_tool: Literal["get_aml_rule_detail"] | None = Field(
        default=None, description="Tool nên gọi thay: thuật ngữ hỏi là một mã luật."
    )
    suggested_rule_ids: list[str] | None = Field(
        default=None, description="Mã luật trùng với thuật ngữ đã chuẩn hoá."
    )
    suggested_term_ids: list[str] | None = Field(
        default=None,
        description="Thuật ngữ có legal_refs trích đúng điều hoặc văn bản được hỏi.",
    )
    suggested_refs: list[str] | None = Field(
        default=None,
        description="Mã điều khoản (ref) có trong CSDL gần nhất với ref hoặc câu được hỏi.",
    )


# ---- 2A parameters ---------------------------------------------------------------------


class _Range(_Model):
    start_date: date = Field(description="Ngày bắt đầu (YYYY-MM-DD, bao gồm).")
    end_date: date = Field(description="Ngày kết thúc (YYYY-MM-DD, bao gồm).")
    calendar_mode: CalendarMode = Field(
        default="business",
        description="business: ngày hiển thị (ngày file + business_clock.offset_days); "
        "file: ngày gốc của dữ liệu IBM AML.",
    )


class SummaryParams(_Range):
    """Read aggregate AML alert totals, monitored transaction counts, CHECK_ERROR counts,
    risk-score stats, USD volume estimates (fx_v1), per-currency totals, HITL review status
    breakdown (open/in_review/decided), and reviewer decision outcomes (GREEN_dismiss,
    AMBER_watch, RED_lock) for a date range. Optionally filter by payment_format, currency,
    or review_status. Cannot return individual customer PII, unmasked account IDs,
    is_laundering labels, or future dates."""

    payment_format: PaymentFormat | None = None
    currency: str | None = Field(
        default=None,
        description="Tên loại tiền trả trong fx-v1.json, ví dụ 'US Dollar', 'Euro', 'Bitcoin'.",
    )
    review_status: ReviewStatusFilter = Field(
        default="all",
        description="review_case.status ('all', 'open', 'in_review', 'decided'); cảnh báo chưa có hồ sơ tính là 'open'.",
    )


class TrendsParams(_Range):
    """Read daily AML alert time-series, day-over-day delta percentages, PSI drift flags,
    and period-level change summary (count delta, volume delta, trend direction) across a
    date range. Use group_by='day' for overall daily trends, group_by='velocity_rule'
    (with optional rule_id) for one or all velocity rules, group_by='payment_format'
    (with optional payment_format) for channel trends, or group_by='currency' for currency
    trends. Cannot forecast future days or return per-customer rows."""

    group_by: TrendGroupBy = "day"
    rule_id: VelocityRule | None = None
    payment_format: PaymentFormat | None = None


class TopRulesParams(_Range):
    """Rank the most frequently triggered velocity rules (RAPID_FAN_OUT, RAPID_FAN_IN,
    BURST_OUT, PASS_THROUGH) and top positive TreeSHAP model reason codes over a date
    range, with alert counts, shares, average scores, and USD estimates. Use this to see
    which rules fired most often in replay data; use get_aml_rule_detail for how a rule is
    defined. Cannot return customer identities or modify rules."""

    include_shap_reasons: bool = True
    top_k: int = Field(default=TOP_K_RULES_DEFAULT, ge=1, le=TOP_K_RULES_MAX)


class BreakdownParams(_Range):
    """Break down flagged AML transactions by payment channel (ACH, Wire, Bitcoin, Cash,
    Cheque, Credit Card, Reinvestment) and by original payment currency (exact native
    amounts plus fx_v1 USD estimates and shares), together with cross-currency transaction
    counts and share. Use breakdown_by='both', 'payment_format', or 'currency'. Cannot sum
    raw amounts across different currencies or return customer PII."""

    breakdown_by: BreakdownBy = "both"
    top_k: int = Field(default=TOP_K_BREAKDOWN_DEFAULT, ge=1, le=TOP_K_BREAKDOWN_MAX)


class DriftNetworkParams(_Model):
    """Read daily AML model drift metrics (score PSI, per-feature PSI, PSI threshold, and
    whether drift was flagged) for played replay days, plus the current run's open alert
    network cluster summary (total open alerts, cluster count, multi-account clusters, hub
    exclusion threshold, and top clusters with masked IDs, scores, counts, USD estimates,
    and top reasons). Leave start_date and end_date unset to read all played drift days;
    open network clusters always cover all open alerts of the current run. Cannot reveal
    unmasked account IDs or customer names."""

    start_date: date | None = Field(
        default=None, description="Lọc báo cáo drift; bỏ trống là mọi ngày đã chạy."
    )
    end_date: date | None = None
    calendar_mode: CalendarMode = "business"
    top_clusters: int = Field(default=TOP_CLUSTERS_DEFAULT, ge=1, le=TOP_CLUSTERS_MAX)


# ---- 2A data: get_aml_summary ----------------------------------------------------------


class SummaryDateRange(_Model):
    start_date: date
    end_date: date
    days_with_data: int = Field(
        ge=0, description="Số ngày replay đã chạy trong khoảng."
    )


class RiskScoreStats(_Model):
    model_version: str
    active_threshold: float | None
    avg_score: float | None = Field(
        description="Trung bình alert.score, bỏ CHECK_ERROR."
    )
    max_score: float | None


class CurrencyVolume(_Model):
    currency: str
    transaction_count: int = Field(ge=0)
    total_amount: str = Field(
        description=f"Tổng chính xác (chuỗi Decimal) theo đúng loại tiền gốc, {_PAID_LEG}."
    )
    amount_usd_estimate_fx_v1: str = Field(description=_USD_HELP)


class ReviewStatusBreakdown(_Model):
    open: int = Field(ge=0, description="Gồm cả cảnh báo chưa có review_case.")
    in_review: int = Field(ge=0)
    decided: int = Field(ge=0)


class ReviewerOutcomeBreakdown(_Model):
    """decision.outcome của hồ sơ transaction_alert đã quyết định."""

    GREEN_dismiss: int = Field(ge=0, description="Bỏ qua")
    AMBER_watch: int = Field(ge=0, description="Theo dõi")
    RED_lock: int = Field(ge=0, description="Khoá tài khoản")


class SummaryData(_Model):
    date_range: SummaryDateRange
    total_transactions_monitored: int = Field(
        ge=0, description="Tổng drift_report.txn_count của các ngày đã chạy."
    )
    total_alerts: int = Field(
        ge=0, description="Số cảnh báo (một tài khoản gửi × một ngày), gồm CHECK_ERROR."
    )
    flagged_transaction_count: int = Field(
        ge=0, description="Tổng cardinality(alert.transaction_ids)."
    )
    alert_rate_pct: float = Field(
        description="total_alerts / total_transactions_monitored × 100, "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    flagged_txn_rate_pct: float = Field(
        description="flagged_transaction_count / total_transactions_monitored × 100, "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    check_error_alerts: int = Field(ge=0)
    unique_flagged_accounts: int = Field(
        ge=0, description="count distinct account_id trong cả khoảng."
    )
    risk_score_stats: RiskScoreStats
    flagged_volume_usd_estimate_fx_v1: str = Field(
        description=f"{_USD_HELP}; tổng các ước tính trong flagged_volume_by_currency."
    )
    flagged_volume_by_currency: list[CurrencyVolume]
    review_status_breakdown: ReviewStatusBreakdown
    reviewer_outcome_breakdown: ReviewerOutcomeBreakdown


# ---- 2A data: get_aml_trends -----------------------------------------------------------


class DayTrendPoint(_Model):
    """One day of `group_by = day` with no filter."""

    date: date
    dimension_value: Literal["ALL"]
    txn_count_monitored: int = Field(ge=0)
    alert_count: int = Field(ge=0)
    flagged_transaction_count: int = Field(ge=0)
    alert_rate_pct: float = Field(
        description="alert_count / txn_count_monitored × 100, "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    flagged_txn_rate_pct: float = Field(
        description="flagged_transaction_count / txn_count_monitored × 100, "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    flagged_volume_usd_estimate_fx_v1: str = Field(description=_USD_HELP)
    avg_score: float | None
    score_psi: float | None
    drift_flagged: bool
    alert_count_delta_pct_vs_prev_day: float | None


class RuleTrendPoint(_Model):
    """One day of one velocity rule (`group_by = velocity_rule`, or a `rule_id` filter): the
    alerts that hit it. No flagged-transaction count or volume (decision 4)."""

    date: date
    dimension_value: VelocityRule
    txn_count_monitored: int = Field(ge=0)
    alert_count: int = Field(ge=0, description="Số cảnh báo có luật này.")
    alert_rate_pct: float = Field(
        description="alert_count / txn_count_monitored × 100, "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    avg_score: float | None
    score_psi: float | None
    drift_flagged: bool
    alert_count_delta_pct_vs_prev_day: float | None


class GroupTrendPoint(_Model):
    """One day of one payment format or currency (`group_by`, or a `payment_format` filter)."""

    date: date
    dimension_value: str
    txn_count_monitored: int = Field(ge=0)
    alerts_touching_count: int = Field(ge=0, description=_TOUCHING_HELP)
    flagged_transaction_count: int = Field(
        ge=0, description=f"Giao dịch bị gắn cờ thuộc nhóm, {_PAID_LEG}."
    )
    total_amount_paid: str | None = Field(
        description="Tổng chính xác theo loại tiền của nhóm (chỉ khi group_by = currency)."
    )
    flagged_volume_usd_estimate_fx_v1: str = Field(description=_USD_HELP)
    avg_score: float | None
    score_psi: float | None
    drift_flagged: bool
    alerts_touching_delta_pct_vs_prev_day: float | None


class PeriodChange(_Model):
    first_date: date
    last_date: date
    count_delta: int = Field(
        description="Ngày cuối trừ ngày đầu, của alert_count hoặc alerts_touching_count."
    )
    count_delta_pct: float | None
    volume_delta_pct: float | None = Field(
        description="Thay đổi % của ước tính USD; null với chuỗi luật vận tốc."
    )
    trend_direction: TrendDirection = Field(
        description=f"stable khi |count_delta_pct| <= {TREND_STABLE_BAND_PCT}."
    )


class TrendsData(_Model):
    group_by: TrendGroupBy
    series: list[DayTrendPoint | RuleTrendPoint | GroupTrendPoint]
    period_change_summary: PeriodChange


# ---- 2A data: get_top_flagged_rules ----------------------------------------------------


class RuleRanking(_Model):
    rule_id: VelocityRule
    label_vi: str
    alert_count: int = Field(ge=0)
    share_of_alerts_pct: float
    avg_score: float | None
    flagged_volume_usd_estimate_fx_v1: str = Field(
        description=f"{_USD_HELP}; mọi giao dịch của các cảnh báo có luật này."
    )


class ReasonRanking(_Model):
    reason_code: str
    group: str
    label_vi: str
    alert_count: int = Field(ge=0)
    share_of_alerts_pct: float
    avg_positive_shap: float


class TopRulesData(_Model):
    total_alerts_analyzed: int = Field(ge=0)
    velocity_rules_ranking: list[RuleRanking]
    shap_reasons_ranking: list[ReasonRanking]


# ---- 2A data: get_channel_and_currency_breakdown ---------------------------------------


class FormatBreakdown(_Model):
    payment_format: PaymentFormat
    label_vi: str
    alerts_touching_count: int = Field(ge=0, description=_TOUCHING_HELP)
    flagged_transaction_count: int = Field(ge=0)
    share_of_flagged_txns_pct: float
    flagged_volume_usd_estimate_fx_v1: str = Field(description=_USD_HELP)


class CurrencyBreakdown(_Model):
    currency: str
    flagged_transaction_count: int = Field(ge=0)
    total_amount_paid_exact: str = Field(
        description=f"Tổng chính xác (chuỗi Decimal) theo loại tiền, {_PAID_LEG}."
    )
    amount_usd_estimate_fx_v1: str = Field(description=_USD_HELP)
    share_of_volume_pct: float = Field(description="Phần của tổng ước tính USD.")


class BreakdownData(_Model):
    total_flagged_transactions: int = Field(ge=0)
    cross_currency_transactions: int = Field(
        ge=0, description="payment_currency khác receiving_currency."
    )
    cross_currency_share_pct: float
    by_payment_format: list[FormatBreakdown]
    by_currency: list[CurrencyBreakdown]


# ---- 2A data: get_aml_drift_and_network_overview ---------------------------------------


class DriftDay(_Model):
    date: date
    txn_count: int = Field(ge=0)
    alert_count: int = Field(ge=0)
    alert_rate_pct: float = Field(
        description="alert_count / txn_count × 100 (drift_report.alert_rate × 100), "
        + _RATE_HELP.format(digits=RATE_DECIMALS)
    )
    score_psi: float | None
    feature_psi: dict[str, float]
    flagged: bool


class ClusterSummary(_Model):
    cluster_id: str
    max_score: float | None
    alert_count: int = Field(ge=0)
    node_count: int = Field(ge=0)
    edge_count: int = Field(ge=0)
    total_amount_usd_estimate_fx_v1: str = Field(
        description=f"{_USD_HELP}; xấp xỉ: từ alert.transactions (tối đa 50 giao dịch mỗi "
        "cảnh báo) qua app.aml_network, cộng bằng số thực"
    )
    top_reason_codes: list[str] = Field(
        description="Tối đa 3 lý do phổ biến nhất trong cụm (luật velocity và lý do mô hình)."
    )
    top_reason_names_vi: list[str] = Field(
        description="Tên tiếng Việt của top_reason_codes theo catalog list_aml_rules, "
        "cùng thứ tự."
    )


class NetworkSummary(_Model):
    open_alerts_total: int = Field(ge=0)
    cluster_count: int = Field(ge=0)
    multi_account_clusters: int = Field(ge=0)
    hub_exclusion_threshold: int = Field(description="app/aml_network.py HUB")
    top_clusters: list[ClusterSummary]


class DriftNetworkData(_Model):
    psi_threshold: float = Field(
        description="ekyc/risk/drift/psi.py PSI_FLAG_THRESHOLD"
    )
    any_drift_flagged: bool
    drift_days: list[DriftDay]
    open_network_summary: NetworkSummary = Field(
        description="Không lọc theo ngày – mọi cảnh báo mở của run hiện tại."
    )


# ---- 2B --------------------------------------------------------------------------------


class ListRulesParams(_Model):
    """List the AML rule catalog (rule_id, Vietnamese name, category, role, threshold
    summary, and auto_locks_account=false), optionally filtered by category ('all',
    'policy', 'velocity', 'drift', 'network', 'model_reason'). Use this when the reviewer
    asks what rules or categories exist; use get_aml_rule_detail for one specific code.
    Cannot return replay alert counts or change thresholds."""

    category: CategoryFilter = "all"


class RuleSummary(_Model):
    """One item of `list_aml_rules`."""

    rule_id: str
    name_vi: str
    category: Category
    role: Role
    threshold_summary: str
    auto_locks_account: Literal[False] = Field(
        description="Luôn false: không luật nào tự khoá tài khoản (D-008)."
    )


class ListRulesData(_Model):
    category: CategoryFilter
    count: int = Field(ge=0)
    rules: list[RuleSummary]


class RuleDetailParams(_Model):
    """Look up the exact definition, parameters, threshold, source reference, and reviewer
    guidance for one specific AML rule or SHAP reason code (e.g. 'T1', 'CHECK_ERROR',
    'RAPID_FAN_OUT', 'RAPID_FAN_IN', 'BURST_OUT', 'PASS_THROUGH', 'PSI_DRIFT_FLAG',
    'AML_NETWORK_CLUSTER', 'PASS_THROUGH_DAYS', 'SENT_TODAY_SHARE', 'SHORT_CYCLE',
    'PAYMENT_FORMAT', 'CROSS_CURRENCY', 'AMOUNT_SENT', 'AMOUNT_THIS_TXN', 'FAN_OUT_DAYS').
    Returns status='not_found' with valid_values when the code is absent from the catalog.
    Cannot return alert counts for a date range or change thresholds."""

    rule_id: str = Field(min_length=1)


ReferenceKind = Literal["law", "wikipedia", "standard"]


class ExternalReference(_Model):
    title: str
    url: str
    kind: ReferenceKind


class RuleDetail(_Model):
    """The data of `get_aml_rule_detail`."""

    rule_id: str
    name_vi: str
    category: Category
    role: Role
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str
    reviewer_guidance: str
    references: list[ExternalReference] = Field(default_factory=list)
    legal_refs: list[LegalRefOut] = Field(default_factory=list)
    auto_locks_account: Literal[False] = Field(
        description="Luôn false: không luật nào tự khoá tài khoản (D-008)."
    )


class LookupTermParams(_Model):
    """Look up a banking or AML term in the curated
    glossary (e.g. 'smurfing', 'structuring', 'layering', 'money mule', 'STR',
    'giao dịch giá trị lớn', 'chuyển tiền điện tử', 'fan_in', 'fan_out', 'cycle'). Returns the Vietnamese
    definition, relevance in this system, related rule codes, standard references, and
    cited legal articles. Returns status='not_found' (with suggested rule codes or terms)
    when the term is not in the glossary. Cannot look up live alert counts or give
    personal legal or investment advice."""

    term: str = Field(min_length=1)


class LegalRefOut(_Model):
    """A resolved legal reference for an AML rule or a glossary term."""

    ref: str
    doc_id: str
    doc_number: str
    title: str
    path: str
    source_url: str
    effective_from: date


class GlossaryEntry(_Model):
    """The data of `lookup_banking_term`: the contract's seven fields, `legal_refs`, and `external_refs`."""

    term_id: str
    term_vi: str
    term_en: str
    definition_vi: str
    relevance_in_system: str
    related_rule_ids: list[str]
    standard_reference: str
    legal_refs: list[LegalRefOut]
    external_refs: list[ExternalReference] = Field(default_factory=list)


# ---- Legal corpus -----------------------------------------------------------------------

LegalKind = Literal["document", "chapter", "section", "article", "clause", "point"]


class LegalNodeSummary(_Model):
    ref: str = Field(min_length=1, max_length=64)
    doc_id: str
    kind: LegalKind
    parent: str | None
    label: str
    path: str
    heading: str = Field(min_length=1)
    source_page: int = Field(ge=1)
    source_url: str


class LegalNode(LegalNodeSummary):
    text: str = Field(description="Nguyên văn của nút.")
    effective_from: date
    effective_to: date | None


class LegalArticleParams(_Model):
    """Read a node of the official AML corpus verbatim. Use an exact ref from
    get_legal_outline or search_legal_articles, e.g. LPCRT_2022/CII or
    LPCRT_2022/D28/K2. Article refs use <doc_id>/D<article>[/K<clause>[/P<point>]];
    Pdd means điểm đ. Returns its parent, breadcrumb, official PDF page, dates and
    children. An unknown ref returns not_found and may suggest nearby refs."""

    ref: str = Field(min_length=1, max_length=64)


class LegalPart(LegalNodeSummary):
    text: str | None = Field(description="Nguyên văn của khoản hoặc điểm nếu có.")
    effective_from: date
    children: list[LegalPart] = Field(default_factory=list)


class LegalArticleData(LegalNode):
    doc_number: str
    document_title: str
    version_label: str
    url: str = Field(description="Official PDF without its page fragment.")
    children: list[LegalPart]
    related_term_ids: list[str]
    related_rule_ids: list[str]


class LegalOutlineParams(_Model):
    """Navigate the Vietnamese AML corpus by chapter, section and article heading.
    Use this first for paraphrased topics, questions about where a topic is covered,
    or searches with weak matches. Pass a known doc_id to focus on one document.
    Omit it for all documents. Use get_legal_article on a returned ref to verify the
    provision's wording before explaining it."""

    doc_id: str | None = Field(default=None)


class LegalOutlineData(_Model):
    nodes: list[LegalNodeSummary] = Field(
        description="Table of contents in source order."
    )


class SearchLegalParams(_Model):
    """Search the checked-in Vietnamese AML legal corpus (LPCRT_2022, QD11_2023, TT27_2025)
    by Vietnamese or English topic keywords (e.g. 'giao dịch đáng ngờ', 'chia nhỏ',
    'tài sản mã hóa', 'chuyển tiền điện tử', 'giá trị lớn'), optionally restricted to one
    doc_id. Returns matching verbatim legal articles/clauses with refs and effective dates.
    Cannot search external websites or give personal legal advice."""

    query: str = Field(min_length=1, max_length=200)
    doc_id: str | None = Field(
        default=None,
        description="Chỉ tìm trong một văn bản: 'LPCRT_2022', 'QD11_2023', hoặc 'TT27_2025'.",
    )
    limit: int = Field(
        default=LEGAL_SEARCH_LIMIT_DEFAULT, ge=1, le=LEGAL_SEARCH_LIMIT_MAX
    )


class LegalHit(LegalNode):
    doc_number: str
    matched_by: Literal["glossary", "phrase", "words"]
    glossary_term_id: str | None


class SearchLegalData(_Model):
    query: str
    doc_id: str | None
    total_matches: int = Field(ge=0, description="Trước khi cắt theo limit.")
    results: list[LegalHit]


class ListLegalParams(_Model):
    """List every official Vietnamese AML legal document loaded in the checked-in corpus
    (doc_id, official doc_number, title, issuer, issued date, effective date, status notes,
    and available article refs). Use this when the reviewer asks which legal documents are
    available. Cannot search external law databases."""

    pass


class LegalDocumentOut(_Model):
    doc_id: str
    doc_number: str
    title: str
    issuer: str
    issued: date
    effective_from: date
    status_note: str | None
    amended_by: str | None
    replaced: str | None
    url: str
    articles_in_document: int = Field(ge=1)
    article_refs: list[str] = Field(description="Các Điều theo thứ tự trong văn bản.")


class ListLegalData(_Model):
    count: int = Field(ge=0)
    documents: list[LegalDocumentOut]


class LawBacklink(_Model):
    kind: Literal["rule", "glossary"]
    id: str
    label: str


class LegalDocumentTree(_Model):
    document: LegalDocumentOut
    nodes: list[LegalNode]
    cited_by: dict[str, list[LawBacklink]] = Field(default_factory=dict)


# ---- every tool ------------------------------------------------------------------------

TOOL_MODELS: Final[dict[str, tuple[type[BaseModel], type[BaseModel]]]] = {
    "get_aml_summary": (SummaryParams, SummaryData),
    "get_aml_trends": (TrendsParams, TrendsData),
    "get_top_flagged_rules": (TopRulesParams, TopRulesData),
    "get_channel_and_currency_breakdown": (BreakdownParams, BreakdownData),
    "get_aml_drift_and_network_overview": (DriftNetworkParams, DriftNetworkData),
    "list_aml_rules": (ListRulesParams, ListRulesData),
    "get_aml_rule_detail": (RuleDetailParams, RuleDetail),
    "lookup_banking_term": (LookupTermParams, GlossaryEntry),
    "get_legal_outline": (LegalOutlineParams, LegalOutlineData),
    "get_legal_article": (LegalArticleParams, LegalArticleData),
    "search_legal_articles": (SearchLegalParams, SearchLegalData),
    "list_legal_documents": (ListLegalParams, ListLegalData),
}
