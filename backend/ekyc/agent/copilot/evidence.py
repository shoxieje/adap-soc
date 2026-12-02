"""Project presentation-safe facts from successful tool answers."""

import re
from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from html import escape
from typing import NamedTuple

from ekyc.agent.guardrails.numbers import number_matches

# A path segment of [] selects an array item. Fields absent from this
# projection cannot enter the answer, even when present in the envelope.
_TOOL_FIELDS = {
    "get_aml_summary": """
        date_range.start_date date_range.end_date date_range.days_with_data
        total_transactions_monitored total_alerts flagged_transaction_count
        alert_rate_pct flagged_txn_rate_pct check_error_alerts unique_flagged_accounts
        risk_score_stats.model_version risk_score_stats.active_threshold
        risk_score_stats.avg_score risk_score_stats.max_score flagged_volume_usd_estimate_fx_v1
        flagged_volume_by_currency.[].currency flagged_volume_by_currency.[].transaction_count
        flagged_volume_by_currency.[].total_amount flagged_volume_by_currency.[].amount_usd_estimate_fx_v1
        review_status_breakdown.open review_status_breakdown.in_review review_status_breakdown.decided
        reviewer_outcome_breakdown.GREEN_dismiss reviewer_outcome_breakdown.AMBER_watch
        reviewer_outcome_breakdown.RED_lock
    """,
    "get_aml_trends": """
        group_by series.[].date series.[].dimension_value series.[].txn_count_monitored
        series.[].alert_count series.[].flagged_transaction_count series.[].flagged_volume_usd_estimate_fx_v1
        series.[].alert_rate_pct series.[].flagged_txn_rate_pct series.[].avg_score
        series.[].score_psi series.[].drift_flagged
        series.[].alerts_touching_count series.[].total_amount_paid
        series.[].alerts_touching_delta_pct_vs_prev_day
        series.[].alert_count_delta_pct_vs_prev_day period_change_summary.first_date
        period_change_summary.last_date period_change_summary.count_delta
        period_change_summary.count_delta_pct period_change_summary.volume_delta_pct
        period_change_summary.trend_direction
    """,
    "get_top_flagged_rules": """
        total_alerts_analyzed velocity_rules_ranking.[].rule_id velocity_rules_ranking.[].label_vi
        velocity_rules_ranking.[].alert_count velocity_rules_ranking.[].share_of_alerts_pct
        velocity_rules_ranking.[].avg_score
        velocity_rules_ranking.[].flagged_volume_usd_estimate_fx_v1
        shap_reasons_ranking.[].reason_code shap_reasons_ranking.[].group
        shap_reasons_ranking.[].label_vi shap_reasons_ranking.[].alert_count
        shap_reasons_ranking.[].share_of_alerts_pct shap_reasons_ranking.[].avg_positive_shap
    """,
    "get_channel_and_currency_breakdown": """
        total_flagged_transactions cross_currency_transactions cross_currency_share_pct
        by_payment_format.[].payment_format by_payment_format.[].label_vi
        by_payment_format.[].alerts_touching_count by_payment_format.[].flagged_transaction_count
        by_payment_format.[].share_of_flagged_txns_pct
        by_payment_format.[].flagged_volume_usd_estimate_fx_v1
        by_currency.[].currency by_currency.[].flagged_transaction_count
        by_currency.[].total_amount_paid_exact by_currency.[].amount_usd_estimate_fx_v1
        by_currency.[].share_of_volume_pct
    """,
    "get_aml_drift_and_network_overview": """
        psi_threshold any_drift_flagged drift_days.[].date drift_days.[].txn_count
        drift_days.[].alert_count drift_days.[].alert_rate_pct drift_days.[].score_psi
        drift_days.[].feature_psi.amount_usd_equiv drift_days.[].feature_psi.from_out_degree
        drift_days.[].feature_psi.from_fan_out drift_days.[].feature_psi.to_fan_in
        drift_days.[].feature_psi.from_n_txns drift_days.[].flagged
        open_network_summary.open_alerts_total open_network_summary.cluster_count
        open_network_summary.multi_account_clusters open_network_summary.hub_exclusion_threshold
        open_network_summary.top_clusters.[].cluster_id open_network_summary.top_clusters.[].max_score
        open_network_summary.top_clusters.[].alert_count open_network_summary.top_clusters.[].node_count
        open_network_summary.top_clusters.[].edge_count
        open_network_summary.top_clusters.[].total_amount_usd_estimate_fx_v1
        open_network_summary.top_clusters.[].top_reason_codes.[]
        open_network_summary.top_clusters.[].top_reason_names_vi.[]
    """,
    "list_aml_rules": """
        category count rules.[].rule_id rules.[].name_vi rules.[].category rules.[].role
        rules.[].threshold_summary rules.[].auto_locks_account
    """,
    "get_aml_rule_detail": """
        rule_id name_vi category role exact_logic
        parameters.model_version parameters.model_sha256 parameters.c1_threshold parameters.threshold parameters.comparison
        parameters.validation_far_pct parameters.validation_recall_pct parameters.validation_ap
        parameters.scoring_window parameters.flag parameters.possible_error_reasons.[]
        parameters.RAPID_FAN_OUT_MIN parameters.RAPID_FAN_IN_MIN parameters.BURST_OUT_MIN
        parameters.PASS_THROUGH_TENTHS.[] parameters.ratio_range_pct parameters.fx_version
        parameters.window parameters.self_transfer_excluded parameters.PSI_FLAG_THRESHOLD
        parameters.DEFAULT_BINS parameters.EPS parameters.DRIFT_FEATURES.[]
        parameters.HUB parameters.TOP_FEATURES parameters.cycle_lengths_detected.[]
        parameters.neighbor_cap parameters.lookback_days_active_model parameters.formula
        parameters.supported_currencies_count parameters.payment_formats.[] parameters.group
        parameters.features.[].feature parameters.features.[].label
        parameters.features.[].description parameters.features.[].unit
        references.[].title references.[].url references.[].kind
        source_code_ref reviewer_guidance auto_locks_account
    """,
    "lookup_banking_term": """
        term_id term_vi term_en definition_vi relevance_in_system related_rule_ids.[]
        standard_reference legal_refs.[].doc_number legal_refs.[].title legal_refs.[].article
        legal_refs.[].issued legal_refs.[].effective_from legal_refs.[].url
        legal_refs.[].status_note legal_refs.[].article_ref
        external_refs.[].title external_refs.[].url external_refs.[].kind
    """,
    "get_legal_article": """
        ref doc_id doc_number document_title article clause point heading text url
        version_label effective_from effective_to parts.[]
    """,
    "search_legal_articles": """
        doc_id total_matches results.[].ref results.[].doc_id results.[].doc_number
        results.[].heading results.[].text results.[].effective_from results.[].matched_by
        results.[].glossary_term_id
    """,
    "list_legal_documents": """
        count documents.[].doc_id documents.[].doc_number documents.[].title
        documents.[].issuer documents.[].issued documents.[].effective_from
        documents.[].status_note documents.[].amended_by documents.[].replaced
        documents.[].url documents.[].article_refs.[]
    """,
}
_PII_FIELD = re.compile(
    r"\b(?:is[_ -]laundering|ground[_ -]truth|full[_ -]name|"
    r"(?:customer|holder|account_holder)[_ -]name|"
    r"email|phone(?:[_ -]number)?|password|hashed_password|cccd|national[_ -]id|"
    r"passport(?:[_ -]number)?|address|date[_ -]of[_ -]birth|dob|"
    r"face[_ -]image|portrait|private[_ -]key|api[_ -]key)\b",
    flags=re.IGNORECASE,
)
_PII_VALUE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[a-z]{2,}|"
    r"(?<![\w.])\d{1,6}/\d{7,}(?!\w)|"
    r"(?<![\w.])(?:[0-9][ -]?){8}[0-9](?:(?:[ -]?[0-9]){1,3})?(?![\w.])|"
    r"(?<!\w)(?:\+?84[ .-]?|0)(?:\d[ .-]?){8}\d(?!\w)|"
    r"data:image/|https?://\S*(?:\.png|\.jpe?g|\.webp|\.gif)\b",
    flags=re.IGNORECASE,
)
_DECIMAL = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?(?:[Ee][+-]?[0-9]+)?")
_DECIMAL_AMOUNT = re.compile(r"[0-9]+(?:\.[0-9]+)?")
_MONEY = {
    "flagged_volume_usd_estimate_fx_v1",
    "total_amount_usd_estimate_fx_v1",
    "total_amount_paid_exact",
    "total_amount",
    "amount_usd_estimate_fx_v1",
    "total_amount_paid",
}


def contains_pii(text: str) -> bool:
    return bool(_PII_FIELD.search(text) or _PII_VALUE.search(text))


class Fact(NamedTuple):
    text: str
    number: Decimal | None = None
    percentage: bool = False
    verbatim: str | None = None

    def matches(self, quote: str) -> bool:
        if quote == self.text:
            return True
        if self.number is None:
            return False
        if self.percentage:
            if not quote.endswith("%"):
                return False
            quote = quote.removesuffix("%").rstrip()
        return number_matches(quote, self.number, ratio=False)


def _fact(value: object, field: str) -> Fact | None:
    if field == "auto_locks_account" and value is not False:
        return None
    monetary = field in _MONEY
    if monetary and not (isinstance(value, str) and _DECIMAL_AMOUNT.fullmatch(value)):
        return None
    if isinstance(value, bool):
        return Fact("Có" if value else "Không")
    if (monetary or isinstance(value, int | float)) and _DECIMAL.fullmatch(str(value)):
        try:
            number = Decimal(str(value))
        except InvalidOperation:
            return None
        if abs(number.adjusted()) > 100:
            return None
        percentage = "_pct" in field
        return Fact(f"{number:f}" + ("%" if percentage else ""), number, percentage)
    if isinstance(value, str) and value.strip() and not contains_pii(value):
        text = escape(" ".join(value.split()), quote=False)
        # Prevent tool text from introducing links, formatting or embedded HTML.
        return Fact(
            escape_markdown(text),
            verbatim=value if field == "text" else None,
        )
    return None


_MARKDOWN_CHARS = r"[\\`*_{}\[\]()~|]"


def escape_markdown(text: str) -> str:
    """`text` with every Markdown control character backslash-escaped."""
    return re.sub(f"({_MARKDOWN_CHARS})", r"\\\1", text)


def unescape_markdown(text: str) -> str:
    """The inverse of `escape_markdown`."""
    return re.sub(rf"\\({_MARKDOWN_CHARS})", r"\1", text)


def _project(
    value: object, selectors: list[str], path: str, field: str, facts: dict[str, Fact]
) -> None:
    if not selectors:
        fact = _fact(value, field)
        if fact is not None:
            facts[path] = fact
        return

    selector, *tail = selectors
    if selector == "[]" and isinstance(value, list):
        for index, item in enumerate(value):
            _project(item, tail, f"{path}[{index}]", field, facts)
    elif isinstance(value, Mapping) and selector != "[]":
        _project(value.get(selector), tail, f"{path}.{selector}", selector, facts)


def collect_facts(tool_outputs: Sequence[Mapping[str, object]]) -> dict[str, Fact]:
    facts: dict[str, Fact] = {}
    for index, output in enumerate(tool_outputs):
        name = output.get("tool_name")
        result = output.get("result")
        if not isinstance(name, str) or name not in _TOOL_FIELDS:
            continue
        if isinstance(result, Mapping) and result.get("status") == "ok":
            for selector in _TOOL_FIELDS[name].split():
                _project(
                    result.get("data"),
                    selector.split("."),
                    f"{name}[{index}]",
                    "",
                    facts,
                )
    return facts
