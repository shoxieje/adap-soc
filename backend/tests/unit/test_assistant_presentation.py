"""The blocks the assistant shows: readable sub-lines, no mechanism labels, a rule's legal basis."""

from app.chatbot.tools_knowledge import get_aml_rule_detail
from ekyc.agent.assistant.presentation import ExecutedCall, build_presentation
from ekyc.contracts.chatbot import ToolMeta, ToolResponse
from ekyc.contracts.chatbot_api import ChatKpiBlock, ChatRuleBlock


def _summary() -> ToolResponse:
    return ToolResponse(
        status="ok",
        data={
            "total_alerts": 675,
            "alert_rate_pct": 0.13981234,
            "flagged_volume_usd_estimate_fx_v1": "6035579638.46",
            "risk_score_stats": {
                "avg_score": 0.31897677,
                "max_score": 0.99811161,
                "active_threshold": 0.05291630327701569,
            },
            "review_status_breakdown": {"open": 675, "in_review": 0, "decided": 0},
            "flagged_volume_by_currency": [
                {
                    "currency": "US Dollar",
                    "transaction_count": 319,
                    "total_amount": "3156254619.65",
                    "amount_usd_estimate_fx_v1": "3156254619.65",
                }
            ],
        },
        meta=ToolMeta(source="test"),
    )


def test_summary_cards_read_as_a_reviewer_reads_them() -> None:
    blocks, _, _ = build_presentation([ExecutedCall("get_aml_summary", {}, _summary())])
    kpi, hitl, table = blocks
    assert isinstance(kpi, ChatKpiBlock) and isinstance(hitl, ChatKpiBlock)
    items = {item.label: item for item in kpi.items}
    assert items["Số cảnh báo"].note == "Tỷ lệ 0,1398%"
    assert items["Điểm rủi ro TB"].note == "Cao nhất 0,9981 · Ngưỡng ≥ 0,0529"
    assert items["Giá trị ước tính"].note is None
    assert hitl.title == "Tiến độ thẩm định"
    assert table.kind == "table"
    assert [c.label for c in table.columns][-1] == "USD ước tính"


def test_rule_block_carries_its_legal_basis() -> None:
    response = ToolResponse.model_validate(get_aml_rule_detail("PASS_THROUGH"))
    blocks, citations, _ = build_presentation(
        [ExecutedCall("get_aml_rule_detail", {"rule_id": "PASS_THROUGH"}, response)]
    )
    [rule] = blocks
    assert isinstance(rule, ChatRuleBlock)
    refs = [ref.article_ref for ref in rule.legal_refs]
    assert refs == [row["ref"] for row in response.data["legal_refs"]]
    assert refs, "PASS_THROUGH cites Điều 28 khoản 1 Luật PCRT"
    cited = {c.source_id for c in citations if c.source_type == "legal_document"}
    assert set(refs) <= cited
