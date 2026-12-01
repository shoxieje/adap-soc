"""The AML Reviewer Copilot's tools: every tool's arguments, its `data`, and the
`{status, data, meta}` answer around it.

The JSON contract is `chatbot/tools_contract.json` on `origin/chatbot/phase1-contracts` at
a0c7ec3. These models are that contract with the decisions the chatbot lead fixed on
30/11/2026; `export_json_schemas()` gives their JSON Schema back, to regenerate the file.

Only the standard library and pydantic are imported: both `app.chatbot` (the tools) and
`ekyc.agent` (the copilot) read this module (import-linter `contracts-leaf`). So the fixed
lists the code owns (the velocity rules, the payment formats, the case statuses) are written
here and a unit test holds them equal to the code's.

The decisions, on top of the JSON contract:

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
12. The legal tools (2C) read `legal_document` / `legal_article`, the official texts word
    for word. A row's `ref` is ours: `<doc_id>/D<article>[/K<clause>[/P<point>]]`. A
    glossary `legal_refs` item names that `ref` in `article_ref` when the corpus has it.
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
    """`response_wrapper_schema.meta` (`tools_contract.json:89-142`), plus the US Dollar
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
    """`response_wrapper_schema` (`tools_contract.json:65-144`)."""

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
    payment_format: PaymentFormat | None = None
    currency: str | None = Field(
        default=None,
        description="Tên loại tiền trả trong fx-v1.json, ví dụ 'US Dollar'.",
    )
    review_status: ReviewStatusFilter = Field(
        default="all",
        description="review_case.status; cảnh báo chưa có hồ sơ tính là 'open'.",
    )


class TrendsParams(_Range):
    group_by: TrendGroupBy = "day"
    rule_id: VelocityRule | None = None
    payment_format: PaymentFormat | None = None


class TopRulesParams(_Range):
    include_shap_reasons: bool = True
    top_k: int = Field(default=TOP_K_RULES_DEFAULT, ge=1, le=TOP_K_RULES_MAX)


class BreakdownParams(_Range):
    breakdown_by: BreakdownBy = "both"
    top_k: int = Field(default=TOP_K_BREAKDOWN_DEFAULT, ge=1, le=TOP_K_BREAKDOWN_MAX)


class DriftNetworkParams(_Model):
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
    category: CategoryFilter = "all"


class RuleSummary(_Model):
    """One item of `list_aml_rules` (`tools_contract.json:1138-1174`)."""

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
    rule_id: str = Field(min_length=1)


class RuleDetail(_Model):
    """The data of `get_aml_rule_detail` (`tools_contract.json:1214-1257`)."""

    rule_id: str
    name_vi: str
    category: Category
    role: Role
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str
    reviewer_guidance: str
    auto_locks_account: Literal[False] = Field(
        description="Luôn false: không luật nào tự khoá tài khoản (D-008)."
    )


class LookupTermParams(_Model):
    term: str = Field(min_length=1)


class LegalRefOut(_Model):
    """One cited legal text, with the article the term rests on ("" for the whole text)."""

    doc_number: str
    title: str
    article: str
    issued: str
    effective_from: str
    url: str
    status_note: str
    article_ref: str | None = Field(
        default=None,
        description="Mã nội bộ của điều/khoản trong CSDL luật (get_legal_article); null "
        "khi trích cả văn bản, một nhóm điều, hoặc điều đó chưa có trong CSDL.",
    )


class GlossaryEntry(_Model):
    """The data of `lookup_banking_term`: the contract's seven fields
    (`tools_contract.json:1291-1328`) and `legal_refs`, which the schema lets a tool add."""

    term_id: str
    term_vi: str
    term_en: str
    definition_vi: str
    relevance_in_system: str
    related_rule_ids: list[str]
    standard_reference: str
    legal_refs: list[LegalRefOut]


# ---- 2C: the legal texts ---------------------------------------------------------------


class LegalArticleParams(_Model):
    ref: str = Field(
        min_length=1,
        max_length=64,
        description="Mã nội bộ, ví dụ LPCRT_2022/D28 (Điều 28) hoặc LPCRT_2022/D28/K2.",
    )


class LegalArticleData(_Model):
    """One article, clause or point, word for word, with its document and validity."""

    ref: str
    doc_id: str
    doc_number: str
    document_title: str
    article: str
    clause: str | None
    point: str | None
    heading: str = Field(description="Tên của Điều.")
    text: str = Field(description="Nguyên văn, không tóm tắt.")
    url: str = Field(description="Bản gốc chính thức của văn bản.")
    version_label: str
    effective_from: date
    effective_to: date | None
    parts: list[str] = Field(description="ref của các khoản/điểm ngay bên dưới.")


class SearchLegalParams(_Model):
    query: str = Field(min_length=1, max_length=200)
    doc_id: str | None = Field(default=None, description="Chỉ tìm trong văn bản này.")
    limit: int = Field(
        default=LEGAL_SEARCH_LIMIT_DEFAULT, ge=1, le=LEGAL_SEARCH_LIMIT_MAX
    )


class LegalHit(_Model):
    ref: str
    doc_id: str
    doc_number: str
    heading: str
    text: str = Field(description="Nguyên văn của điều/khoản/điểm khớp.")
    effective_from: date
    matched_by: Literal["glossary", "phrase", "all_words"] = Field(
        description="glossary: thuật ngữ trong từ điển trích điều này; phrase: cả cụm từ "
        "có trong nguyên văn; all_words: mọi từ có trong nguyên văn (không dấu)."
    )
    glossary_term_id: str | None


class SearchLegalData(_Model):
    query: str
    doc_id: str | None
    total_matches: int = Field(ge=0, description="Trước khi cắt theo limit.")
    results: list[LegalHit]


class ListLegalParams(_Model):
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
    article_refs: list[str] = Field(description="Các Điều của văn bản có trong CSDL.")


class ListLegalData(_Model):
    count: int = Field(ge=0)
    documents: list[LegalDocumentOut]


# ---- 2D params & data: search_banking_web ----------------------------------------------


class WebSearchParams(_Model):
    query: str = Field(
        min_length=2,
        max_length=200,
        description="Câu hỏi hoặc từ khóa nghiệp vụ ngân hàng/AML cần tra cứu trên Internet.",
    )
    limit: int = Field(default=3, ge=1, le=5)


class WebSearchHit(_Model):
    title: str
    snippet: str
    url: str
    source_domain: str


class WebSearchData(_Model):
    query: str
    total_results: int = Field(ge=0)
    results: list[WebSearchHit]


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
    "get_legal_article": (LegalArticleParams, LegalArticleData),
    "search_legal_articles": (SearchLegalParams, SearchLegalData),
    "list_legal_documents": (ListLegalParams, ListLegalData),
    "search_banking_web": (WebSearchParams, WebSearchData),
}


def export_json_schemas() -> dict[str, dict[str, Any]]:
    """Each tool's `params` and `data` JSON Schema, to regenerate `tools_contract.json`."""
    return {
        name: {"params": params.model_json_schema(), "data": data.model_json_schema()}
        for name, (params, data) in TOOL_MODELS.items()
    }
