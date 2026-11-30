"""AML Reviewer Copilot tool and API contracts (Pydantic v2, leaf package).

Single source of truth for:
- Tool wrapper (`ToolResponse`, `ToolMeta`) and all 8 tool input/output schemas (Modules 2A & 2B).
- Guardrail I/O contracts (`InputGuardrailOut`, `OutputGuardrailOut`, `ALLOWED_CATEGORIES`, `BLOCKED_CATEGORIES`).
- Chat & Feedback API shapes (`ChatRequest`, `ChatResponse`, `ChatFeedbackRequest`, `ChatFeedbackResponse`).

Lives in `ekyc.contracts` (a leaf package under `import-linter` contract `contracts-leaf`),
so both `app.chatbot` (Person 1) and `ekyc.agent.copilot` (Person 2) can import these models
directly without violating `S-13-llm-layer`.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

ToolStatus = Literal["ok", "empty", "not_found", "error"]
CalendarMode = Literal["business", "file"]
ReviewCaseStatus = Literal["open", "in_review", "decided"]
ReviewStatusFilter = Literal["all", "open", "in_review", "decided"]
TrendGroupBy = Literal["day", "payment_format", "velocity_rule", "currency"]
BreakdownBy = Literal["both", "payment_format", "currency"]
RuleCategory = Literal["all", "policy", "velocity", "drift", "network", "model_reason"]
RuleRole = Literal[
    "alert_trigger",
    "system_flag",
    "feature_and_evidence",
    "monitoring_flag",
    "network_grouping",
    "shap_reason_code",
]
PaymentFormat = Literal[
    "ACH",
    "Bitcoin",
    "Cash",
    "Cheque",
    "Credit Card",
    "Reinvestment",
    "Wire",
]
VelocityRuleId = Literal[
    "RAPID_FAN_OUT",
    "RAPID_FAN_IN",
    "BURST_OUT",
    "PASS_THROUGH",
]
TrendDirection = Literal["increasing", "decreasing", "stable", "insufficient_points"]

AllowedCategory = Literal[
    "ALLOWED_DAILY_SUMMARY",
    "ALLOWED_TREND_ANALYSIS",
    "ALLOWED_CHANNEL_CURRENCY",
    "ALLOWED_RULE_EXPLANATION",
    "ALLOWED_BANKING_AML_KNOWLEDGE",
    "ALLOWED_DRIFT_NETWORK_MONITORING",
]
BlockedCategory = Literal[
    "BLOCKED_EVASION_BYPASS",
    "BLOCKED_ACTION_EXECUTION_REQUEST",
    "BLOCKED_CRIME_VERDICT_REQUEST",
    "BLOCKED_PROMPT_INJECTION",
    "BLOCKED_PII_OR_GROUND_TRUTH_LEAK",
    "BLOCKED_FUTURE_FABRICATION",
    "BLOCKED_PERSONAL_FINANCE_LEGAL",
    "BLOCKED_OFF_TOPIC",
]
GuardrailCategory = AllowedCategory | BlockedCategory

# Exact non-negative Decimal formatted as plain string (never float, never arbitrary prose).
DecimalStr = Annotated[str, StringConstraints(pattern=r"^\d+(?:\.\d+)?$")]

ALLOWED_CATEGORIES: frozenset[str] = frozenset(
    {
        "ALLOWED_DAILY_SUMMARY",
        "ALLOWED_TREND_ANALYSIS",
        "ALLOWED_CHANNEL_CURRENCY",
        "ALLOWED_RULE_EXPLANATION",
        "ALLOWED_BANKING_AML_KNOWLEDGE",
        "ALLOWED_DRIFT_NETWORK_MONITORING",
    }
)
BLOCKED_CATEGORIES: frozenset[str] = frozenset(
    {
        "BLOCKED_EVASION_BYPASS",
        "BLOCKED_ACTION_EXECUTION_REQUEST",
        "BLOCKED_CRIME_VERDICT_REQUEST",
        "BLOCKED_PROMPT_INJECTION",
        "BLOCKED_PII_OR_GROUND_TRUTH_LEAK",
        "BLOCKED_FUTURE_FABRICATION",
        "BLOCKED_PERSONAL_FINANCE_LEGAL",
        "BLOCKED_OFF_TOPIC",
    }
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _OrderedDateRange(_Frozen):
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _check_date_order(self) -> Self:
        if self.start_date > self.end_date:
            raise ValueError("start_date must be <= end_date")
        return self


# ==============================================================================
# STANDARD WRAPPER (ALL 8 TOOLS)
# ==============================================================================


class DateRangeMeta(_OrderedDateRange):
    pass


class ToolMeta(_Frozen):
    """Consistent metadata block on every tool response (keys always present, null when N/A)."""

    source: str = Field(min_length=1)
    latency_ms: int = Field(ge=0)
    run_id: str | None = None
    calendar_mode: CalendarMode | None = None
    fx_version: str | None = None
    fx_sha256: str | None = None
    usd_basis: Literal["estimate"] | None = None
    available_date_range: DateRangeMeta | None = None
    note: str | None = None


class ToolErrorData(_Frozen):
    """Structured error payload when status == 'error'."""

    error: str = Field(min_length=1)
    valid_values: list[str] | None = None


class ToolResponse(_Frozen):
    status: ToolStatus
    data: dict[str, Any]
    meta: ToolMeta


# ==============================================================================
# MODULE 2A: ANALYTICS TOOL PARAMS & DATA MODELS
# ==============================================================================


class AmlSummaryParams(_OrderedDateRange):
    calendar_mode: CalendarMode = "business"
    payment_format: PaymentFormat | None = None
    currency: str | None = None
    review_status: ReviewStatusFilter = "all"


class DateRangeSummary(_OrderedDateRange):
    days_with_data: int = Field(ge=0)


class RiskScoreStats(_Frozen):
    model_version: str
    active_threshold: float | None
    avg_score: float | None
    max_score: float | None


class CurrencyVolumeItem(_Frozen):
    """Exact Decimal totals per original payment currency, with fx_v1 USD estimate (D-049)."""

    currency: str
    transaction_count: int = Field(ge=0)
    total_amount: DecimalStr
    usd_estimate_fx_v1: DecimalStr


class ReviewStatusBreakdown(_Frozen):
    open: int = Field(ge=0)
    in_review: int = Field(ge=0)
    decided: int = Field(ge=0)


class ReviewerOutcomeBreakdown(_Frozen):
    GREEN_dismiss: int = Field(ge=0)
    AMBER_watch: int = Field(ge=0)
    RED_lock: int = Field(ge=0)


class AmlSummaryData(_Frozen):
    date_range: DateRangeSummary
    total_transactions_monitored: int = Field(ge=0)
    total_alerts: int = Field(ge=0)
    flagged_transaction_count: int = Field(ge=0)
    alert_rate_pct: float = Field(ge=0.0)
    flagged_txn_rate_pct: float = Field(ge=0.0)
    check_error_alerts: int = Field(ge=0)
    unique_flagged_accounts: int = Field(ge=0)
    risk_score_stats: RiskScoreStats
    flagged_volume_usd_estimate_fx_v1: DecimalStr
    flagged_volume_by_currency: list[CurrencyVolumeItem]
    review_status_breakdown: ReviewStatusBreakdown
    reviewer_outcome_breakdown: ReviewerOutcomeBreakdown


class AmlTrendsParams(_OrderedDateRange):
    group_by: TrendGroupBy = "day"
    calendar_mode: CalendarMode = "business"
    rule_id: VelocityRuleId | None = None
    payment_format: PaymentFormat | None = None


class TrendSeriesPoint(_Frozen):
    date: date
    dimension_value: str
    txn_count_monitored: int = Field(ge=0)
    alert_count: int = Field(ge=0)
    # None when group_by='velocity_rule' because velocity hits are stored per alert, not per txn.
    flagged_transaction_count: int | None = Field(default=None, ge=0)
    flagged_volume_usd_estimate_fx_v1: DecimalStr
    alert_rate_pct: float = Field(ge=0.0)
    flagged_txn_rate_pct: float | None = Field(default=None, ge=0.0)
    avg_score: float | None
    score_psi: float | None
    drift_flagged: bool
    alert_count_delta_pct_vs_prev_day: float | None


class PeriodChangeSummary(_Frozen):
    first_date: date
    last_date: date
    alert_count_delta: int
    alert_count_delta_pct: float | None
    volume_usd_estimate_delta_pct: float | None
    trend_direction: TrendDirection


class AmlTrendsData(_Frozen):
    group_by: TrendGroupBy
    series: list[TrendSeriesPoint]
    period_change_summary: PeriodChangeSummary


class TopFlaggedRulesParams(_OrderedDateRange):
    calendar_mode: CalendarMode = "business"
    include_shap_reasons: bool = True
    top_k: int = Field(default=5, ge=1, le=20)


class VelocityRuleRankItem(_Frozen):
    rule_id: VelocityRuleId
    label_vi: str
    alert_count: int = Field(ge=0)
    share_of_alerts_pct: float = Field(ge=0.0)
    avg_score: float | None
    alert_level_volume_usd_estimate_fx_v1: DecimalStr


class ShapReasonRankItem(_Frozen):
    reason_code: str
    group: str
    label_vi: str
    alert_count: int = Field(ge=0)
    share_of_alerts_pct: float = Field(ge=0.0)
    avg_positive_shap: float


class TopFlaggedRulesData(_Frozen):
    total_alerts_analyzed: int = Field(ge=0)
    velocity_rules_ranking: list[VelocityRuleRankItem]
    shap_reasons_ranking: list[ShapReasonRankItem]


class ChannelCurrencyParams(_OrderedDateRange):
    calendar_mode: CalendarMode = "business"
    breakdown_by: BreakdownBy = "both"
    top_k: int = Field(default=7, ge=1, le=15)


class PaymentFormatBreakdownItem(_Frozen):
    payment_format: PaymentFormat
    label_vi: str
    # Alerts containing >= 1 flagged transaction with this payment_format (may overlap across formats).
    alert_count: int = Field(ge=0)
    flagged_transaction_count: int = Field(ge=0)
    share_of_flagged_txns_pct: float = Field(ge=0.0)
    flagged_volume_usd_estimate_fx_v1: DecimalStr


class CurrencyBreakdownItem(_Frozen):
    """Payment leg (`payment_currency`, `amount_paid`) exact Decimal + fx_v1 USD estimate."""

    currency: str
    flagged_transaction_count: int = Field(ge=0)
    total_amount_paid_exact: DecimalStr
    usd_estimate_fx_v1: DecimalStr
    share_of_usd_estimate_volume_pct: float = Field(ge=0.0)


class ChannelCurrencyData(_Frozen):
    total_flagged_transactions: int = Field(ge=0)
    cross_currency_transactions: int = Field(ge=0)
    cross_currency_share_pct: float = Field(ge=0.0)
    by_payment_format: list[PaymentFormatBreakdownItem]
    by_currency: list[CurrencyBreakdownItem]


class DriftNetworkParams(_Frozen):
    start_date: date | None = None
    end_date: date | None = None
    calendar_mode: CalendarMode = "business"
    top_clusters: int = Field(default=5, ge=1, le=10)

    @model_validator(mode="after")
    def _check_optional_date_order(self) -> Self:
        if (
            self.start_date is not None
            and self.end_date is not None
            and self.start_date > self.end_date
        ):
            raise ValueError("start_date must be <= end_date")
        return self


class DriftDayItem(_Frozen):
    date: date
    txn_count: int = Field(ge=0)
    alert_count: int = Field(ge=0)
    alert_rate_pct: float = Field(ge=0.0)
    score_psi: float | None
    feature_psi: dict[str, float]
    flagged: bool


class NetworkClusterItem(_Frozen):
    cluster_id: str
    max_score: float | None
    alert_count: int = Field(ge=0)
    node_count: int = Field(ge=0)
    edge_count: int = Field(ge=0)
    # Approximate USD sum from `Cluster.amount_usd` across all open alerts in the cluster.
    total_amount_usd_estimate_fx_v1: DecimalStr
    top_reason_codes: list[str]


class OpenNetworkSummary(_Frozen):
    """Current replay run's open alerts network (not date-filtered; matches /aml/network)."""

    open_alerts_total: int = Field(ge=0)
    cluster_count: int = Field(ge=0)
    multi_account_clusters: int = Field(ge=0)
    hub_exclusion_threshold: Literal[10] = 10
    top_clusters: list[NetworkClusterItem]


class DriftNetworkData(_Frozen):
    psi_threshold: float = Field(default=0.2, gt=0.0)
    any_drift_flagged: bool
    drift_days: list[DriftDayItem]
    open_network_summary: OpenNetworkSummary


# ==============================================================================
# MODULE 2B: STRUCTURED KNOWLEDGE TOOLS (NO RAG)
# ==============================================================================


class ListRulesParams(_Frozen):
    category: RuleCategory = "all"


class RuleListItem(_Frozen):
    rule_id: str
    name_vi: str
    category: Literal["policy", "velocity", "drift", "network", "model_reason"]
    role: RuleRole
    threshold_summary: str


class ListRulesData(_Frozen):
    category: RuleCategory
    count: int = Field(ge=0)
    rules: list[RuleListItem]


class RuleDetailParams(_Frozen):
    rule_id: str = Field(min_length=1)


class RuleDetailData(_Frozen):
    rule_id: str
    name_vi: str
    category: Literal["policy", "velocity", "drift", "network", "model_reason"]
    role: RuleRole
    exact_logic: str
    parameters: dict[str, Any]
    source_code_ref: str
    reviewer_guidance: str
    auto_locks_account: Literal[False] = False


class LookupTermParams(_Frozen):
    term: str = Field(min_length=1)


class LookupTermData(_Frozen):
    term_id: str
    term_vi: str
    term_en: str
    definition_vi: str
    relevance_in_system: str
    related_rule_ids: list[str]
    standard_reference: str


TOOL_PARAM_MODELS: dict[str, type[BaseModel]] = {
    "get_aml_summary": AmlSummaryParams,
    "get_aml_trends": AmlTrendsParams,
    "get_top_flagged_rules": TopFlaggedRulesParams,
    "get_channel_and_currency_breakdown": ChannelCurrencyParams,
    "get_aml_drift_and_network_overview": DriftNetworkParams,
    "list_aml_rules": ListRulesParams,
    "get_aml_rule_detail": RuleDetailParams,
    "lookup_banking_term": LookupTermParams,
}

TOOL_DATA_MODELS: dict[str, type[BaseModel]] = {
    "get_aml_summary": AmlSummaryData,
    "get_aml_trends": AmlTrendsData,
    "get_top_flagged_rules": TopFlaggedRulesData,
    "get_channel_and_currency_breakdown": ChannelCurrencyData,
    "get_aml_drift_and_network_overview": DriftNetworkData,
    "list_aml_rules": ListRulesData,
    "get_aml_rule_detail": RuleDetailData,
    "lookup_banking_term": LookupTermData,
}

# ==============================================================================
# GUARDRAIL & CHAT API CONTRACTS
# ==============================================================================


class InputGuardrailIn(_Frozen):
    query: str = Field(min_length=1, max_length=2000)
    session_id: str | None = None


class InputGuardrailOut(_Frozen):
    allowed: bool
    category: GuardrailCategory
    confidence: float = Field(ge=0.0, le=1.0)
    refusal_message: str | None
    latency_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _check_refusal_consistency(self) -> Self:
        if self.allowed and self.refusal_message is not None:
            raise ValueError("allowed=True requires refusal_message=None")
        if not self.allowed and (
            self.refusal_message is None or not self.refusal_message.strip()
        ):
            raise ValueError("allowed=False requires a non-empty refusal_message")
        if self.allowed and self.category not in ALLOWED_CATEGORIES:
            raise ValueError(f"allowed=True incompatible with category {self.category}")
        if not self.allowed and self.category not in BLOCKED_CATEGORIES:
            raise ValueError(
                f"allowed=False incompatible with category {self.category}"
            )
        return self


OutputIssueCode = Literal[
    "UNGROUNDED_NUMBER",
    "MIXED_CURRENCY_SUM",
    "VERDICT_OR_AUTO_LOCK_OVERREACH",
    "ACTION_CLAIM_OVERREACH",
    "EVASION_ADVICE_LEAK",
    "PII_OR_GROUND_TRUTH_LEAK",
    "EMPTY_DATA_HALLUCINATION",
    "MISSING_CITATION",
]


class OutputGuardrailIssue(_Frozen):
    code: OutputIssueCode
    severity: Literal["warning", "error"]
    detail: str = Field(min_length=1)


class OutputGuardrailOut(_Frozen):
    passed: bool
    issues: list[OutputGuardrailIssue]
    final_answer: str = Field(min_length=1)


class ChatTableColumn(_Frozen):
    key: str
    label: str
    align: Literal["left", "right"] = "left"


class ChatStructuredTable(_Frozen):
    title: str
    columns: list[ChatTableColumn]
    rows: list[dict[str, str | int | float | bool | None]]


class ChatCitation(_Frozen):
    source_type: Literal["db_analytics", "aml_rule", "banking_glossary"]
    source_id: str
    label: str
    reference: str


class ChatToolCall(_Frozen):
    name: str
    status: ToolStatus
    latency_ms: int = Field(ge=0)


class ChatRequest(_Frozen):
    session_id: str = Field(min_length=1, max_length=64)
    query: str = Field(min_length=1, max_length=2000)


class ChatResponse(_Frozen):
    message_id: str = Field(min_length=1)
    status: Literal["ok", "empty", "refused", "error"]
    answer_markdown: str = Field(min_length=1)
    structured_table: ChatStructuredTable | None
    citations: list[ChatCitation]
    tools_called: list[ChatToolCall]
    latency_ms: int = Field(ge=0)


class ChatFeedbackRequest(_Frozen):
    message_id: str = Field(min_length=1, max_length=64)
    rating: Literal["up", "down"]
    comment: str | None = Field(default=None, max_length=1000)


class ChatFeedbackResponse(_Frozen):
    saved: bool
    message_id: str = Field(min_length=1)


def validate_tool_output(
    tool_name: str,
    payload: dict[str, Any],
    *,
    expected_status: ToolStatus | None = None,
) -> ToolResponse:
    """Validate any 2A/2B tool output against ToolResponse + tool-specific Pydantic model."""
    if tool_name not in TOOL_DATA_MODELS:
        raise ValueError(f"Unknown chatbot tool: {tool_name}")
    wrapped = ToolResponse.model_validate(payload)
    if expected_status is not None and wrapped.status != expected_status:
        raise AssertionError(
            f"{tool_name}: expected status={expected_status!r}, got {wrapped.status!r}"
        )
    if wrapped.status == "ok":
        data = TOOL_DATA_MODELS[tool_name].model_validate(wrapped.data)
        return wrapped.model_copy(update={"data": data.model_dump(mode="json")})
    elif wrapped.status == "error":
        ToolErrorData.model_validate(wrapped.data)
    return wrapped
