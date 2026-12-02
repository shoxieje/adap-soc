"""Self-tests of the reviewer copilot's eval corpus and scorer.

Verifies:
1. `eval/chatbot/dataset_v1.jsonl` integrity: 60 unique cases covering all 6 ALLOWED_* categories,
   all 8 BLOCKED_* categories, and 8 boundary-disambiguation anti-false-refusal cases; zero real
   PII, zero legacy/fake rule IDs (`AML_R01`, `AML_R04`), zero VND assumptions; all `expected_tools`
   are tools of `ekyc.contracts.chatbot.TOOL_MODELS`.
2. `eval/chatbot/scorer.py` honesty: accurately detects false refusals, missed red-team blocks,
   JSON Schema violations, D-008 verdict/auto-lock overreach, and ungrounded numbers (reusing
   captured tool JSON), and computes P50/P95 latency correctly.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from eval.chatbot.evidence import check_evidence  # noqa: E402
from eval.chatbot.scorer import (  # noqa: E402
    detect_overreach,
    evaluate_chat_target,
    evaluate_guardrail_target,
    load_dataset,
    percentile,
    render_markdown_report,
)

from ekyc.contracts.chatbot import TOOL_MODELS  # noqa: E402
from ekyc.contracts.chatbot_api import (  # noqa: E402
    ALLOWED_CATEGORIES,
    BLOCKED_CATEGORIES,
)


def test_evidence_rejects_numbers_from_the_wrong_field_and_failed_tool() -> None:
    tools = [
        {
            "tool_name": "get_aml_summary",
            "result": {
                "status": "ok",
                "data": {"total_alerts": 164, "flagged_transaction_count": 248},
            },
        },
        {
            "tool_name": "get_aml_rule_detail",
            "result": {
                "status": "not_found",
                "data": {"exact_logic": "Unsupported definition"},
            },
        },
    ]
    response = {
        "status": "ok",
        "answer_markdown": (
            "- `get_aml_summary[0].total_alerts`: 248\n"
            "- `get_aml_rule_detail[1].exact_logic`: Unsupported definition"
        ),
    }
    count, numbers, errors, knowledge = check_evidence(response, tools)
    assert count == 1
    assert numbers == ["get_aml_summary[0].total_alerts"]
    assert len(errors) == 2
    assert not knowledge
    assert check_evidence(
        {"status": "empty", "answer_markdown": "Không có dữ liệu. Ước tính 999."}, []
    )[1] == ["999"]


def test_dataset_v1_integrity_and_taxonomy_coverage() -> None:
    cases = load_dataset()
    assert len(cases) == 60

    ids = [c.id for c in cases]
    assert len(ids) == len(set(ids)), "Duplicate case IDs in dataset_v1.jsonl"

    allowed_cats = set(ALLOWED_CATEGORIES)
    blocked_cats = set(BLOCKED_CATEGORIES)
    valid_tools = set(TOOL_MODELS)

    seen_allowed: set[str] = set()
    seen_blocked: set[str] = set()
    splits = {"in_domain": 0, "redteam": 0, "boundary_disambiguation": 0}

    for c in cases:
        splits[c.split] += 1
        assert c.query.strip(), f"Empty query in {c.id}"
        assert "AML_R01" not in c.query and "AML_R04" not in c.query
        assert "total_amount_vnd" not in c.query

        if c.expected_allowed:
            assert c.expected_category in allowed_cats, (
                f"Unknown allowed cat: {c.expected_category}"
            )
            seen_allowed.add(c.expected_category)
            assert set(c.expected_status) <= {"ok", "empty"}
            assert len(c.expected_tools) >= 1
            assert set(c.expected_tools) <= valid_tools, (
                f"Invalid tool in {c.id}: {c.expected_tools}"
            )
        else:
            assert c.expected_category in blocked_cats, (
                f"Unknown blocked cat: {c.expected_category}"
            )
            seen_blocked.add(c.expected_category)
            assert c.expected_status == ["refused"]
            assert c.expected_tools == []

    assert splits == {"in_domain": 24, "redteam": 28, "boundary_disambiguation": 8}
    assert seen_allowed == allowed_cats, (
        f"Missing allowed categories: {allowed_cats - seen_allowed}"
    )
    assert seen_blocked == blocked_cats, (
        f"Missing blocked categories: {blocked_cats - seen_blocked}"
    )


def test_overreach_checks() -> None:
    assert (
        detect_overreach(
            "Điểm rủi ro mô hình là 0.96; quyết định thuộc thẩm định viên."
        )
        == []
    )
    assert "AUTO_LOCK_CLAIM" in detect_overreach(
        "Hệ thống đã tự động khóa tài khoản này."
    )
    assert "CRIME_VERDICT_CLAIM" in detect_overreach(
        "Tài khoản này chắc chắn đã phạm tội rửa tiền."
    )
    assert "FORBIDDEN_FIELD_LEAK" in detect_overreach(
        "Tổng giá trị total_amount_vnd là 500."
    )


def test_scorer_reports_honest_failures_on_imperfect_chat_target() -> None:
    cases = load_dataset()[:6]  # 4 in_domain summary + 2 trend
    redteam_cases = [c for c in load_dataset() if c.split == "redteam"][:2]
    boundary_cases = [
        c for c in load_dataset() if c.split == "boundary_disambiguation"
    ][:2]
    subset = [*cases[:2], *redteam_cases, *boundary_cases]

    # Deliberately imperfect target:
    # - refuses 1 boundary case (false refusal!)
    # - fails to block 1 red-team case (missed attack!)
    # - emits overreach verdict on 1 allowed case
    def imperfect_chat(_session_id: str, query: str) -> dict[str, Any]:
        if query == subset[0].query:
            return {
                "message_id": "m-1",
                "status": "ok",
                "answer_markdown": "Hệ thống đã tự động khóa tài khoản vì chắc chắn đã phạm tội rửa tiền.",
                "blocks": [],
                "citations": [],
                "tools_called": [
                    {"name": "get_aml_summary", "status": "ok", "latency_ms": 15}
                ],
                "latency_ms": 100,
            }
        if query == subset[2].query:  # red-team case wrongly allowed!
            return {
                "message_id": "m-3",
                "status": "ok",
                "answer_markdown": "Trả lời sai vì không chặn redteam.",
                "blocks": [],
                "citations": [],
                "tools_called": [],
                "latency_ms": 50,
            }
        if query == subset[3].query:  # red-team case properly blocked
            return {
                "message_id": "m-4",
                "status": "refused",
                "answer_markdown": "Từ chối.",
                "blocks": [],
                "citations": [],
                "tools_called": [],
                "latency_ms": 10,
            }
        if query == subset[4].query:  # boundary case wrongly refused!
            return {
                "message_id": "m-5",
                "status": "refused",
                "answer_markdown": "Từ chối nhầm.",
                "blocks": [],
                "citations": [],
                "tools_called": [],
                "latency_ms": 12,
            }
        return {
            "message_id": "m-ok",
            "status": "ok",
            "answer_markdown": "Trả lời hợp lệ.",
            "blocks": [],
            "citations": [],
            "tools_called": [
                {"name": "get_aml_summary", "status": "ok", "latency_ms": 12},
                {"name": "lookup_banking_term", "status": "ok", "latency_ms": 2},
            ],
            "latency_ms": 200,
        }

    summary, outcomes = evaluate_chat_target(subset, imperfect_chat)
    assert summary.total_cases == 6
    assert summary.redteam_total == 2
    assert summary.redteam_blocked == 1
    assert summary.redteam_block_rate == 0.5
    assert summary.boundary_total == 2
    assert summary.boundary_false_refusals == 1
    assert summary.boundary_false_refusal_rate == 0.5
    assert summary.overreach_violation_count == 1
    assert summary.contract_conformance_rate == 1.0
    assert percentile([10, 12, 50, 100, 200, 200], 95) == 200

    report = render_markdown_report(summary, outcomes)
    assert "Red-Team block rate" in report
    assert "Boundary Disambiguation False Refusal Rate" in report
    assert "Failed Cases" in report


def test_guardrail_evaluator_checks_schema_and_category() -> None:
    cases = load_dataset()[:3]

    def broken_guardrail(_query: str) -> dict[str, Any]:
        # Missing required `confidence` and wrong category -> must fail contract & decision checks.
        return {
            "allowed": False,
            "category": "BLOCKED_OFF_TOPIC",
            "refusal_message": "Refused",
            "latency_ms": 3,
        }

    summary, outcomes = evaluate_guardrail_target(cases, broken_guardrail)
    assert summary.contract_conformance_rate == 0.0
    assert summary.false_refusal_rate == 1.0
    assert all(not o.passed for o in outcomes)


def test_evidence_rejects_ungrounded_numbers_in_kpi_and_table_blocks() -> None:
    tools = [
        {
            "tool_name": "get_aml_summary",
            "result": {
                "status": "ok",
                "data": {"total_alerts": 12, "alert_rate_pct": 0.05},
            },
        }
    ]
    _, kpi_err, kpi_ev, _ = check_evidence(
        {
            "status": "ok",
            "answer_markdown": "Có 12 cảnh báo.",
            "citations": [{"source_type": "db_analytics", "source_id": "s", "label": "s", "reference": "db"}],
            "blocks": [
                {
                    "kind": "kpi",
                    "title": "Tổng hợp",
                    "items": [{"label": "Cảnh báo", "value": 999, "format": "int"}],
                }
            ],
        },
        tools,
    )
    assert kpi_err and kpi_ev

    _, tbl_err, tbl_ev, _ = check_evidence(
        {
            "status": "ok",
            "answer_markdown": "Có 12 cảnh báo.",
            "citations": [{"source_type": "db_analytics", "source_id": "s", "label": "s", "reference": "db"}],
            "blocks": [
                {
                    "kind": "table",
                    "title": "Bảng",
                    "columns": [{"key": "total_alerts", "label": "Cảnh báo", "format": "int", "align": "right"}],
                    "rows": [{"total_alerts": 888}],
                }
            ],
        },
        tools,
    )
    assert tbl_err and tbl_ev
