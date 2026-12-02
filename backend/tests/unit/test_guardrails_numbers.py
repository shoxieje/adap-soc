"""Table-driven tests for shared number matching and prose number provenance (VI and EN)."""

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest

from ekyc.agent.guardrails.numbers import (
    number_matches,
    numbers_come_from_tools,
    ungrounded_numbers,
)


@dataclass(frozen=True)
class _FakeCall:
    name: str
    result: object


@pytest.mark.parametrize(
    ("quote", "expected", "ratio", "ok"),
    [
        ("0.125", 0.125, True, True),
        ("0,125", 0.125, True, True),
        ("12.5%", 0.125, True, True),
        ("12,5%", 0.125, True, True),
        ("50 %", 0.5, True, True),
        ("1 200", 1200, False, True),
        ("1,000.50", 1000.5, False, True),
        ("1.000,50", 1000.5, False, True),
        ("1,234,567", 1234567, False, True),
        ("1.234.567", 1234567, False, True),
        ("14,820,450.01", Decimal("14820450.01"), False, True),
        ("14.820.450,01", Decimal("14820450.01"), False, True),
        # Ambiguous single-separator grouping stays rejected in strict number_matches
        ("1,200", 1200, False, False),
        ("1.000", 1000, False, False),
        ("1.000.50", 1000.5, False, False),
        ("0.12", 0.125, True, False),
        ("120%", 1200, False, False),
    ],
)
def test_number_matches_handles_grouping_decimals_and_ratios(
    quote: str, expected: float | Decimal, ratio: bool, ok: bool
) -> None:
    assert number_matches(quote, expected, ratio=ratio) is ok


@pytest.mark.parametrize(
    ("text", "result", "expected"),
    [
        (
            "Đã gửi 3 giao dịch, tổng 1250.50 USD.",
            {"sent": 3, "total": "1250.50"},
            True,
        ),
        (
            "Đã gửi 3 giao dịch, tổng 1250,50 USD.",
            {"sent": 3, "total": "1250.50"},
            False,
        ),
        ("Total 1,250.50 USD.", {"total": "1250.50"}, False),
        ("Sent 4 transactions.", {"sent": 3}, False),
        ("Không có giao dịch nào.", {"sent": 0}, True),
    ],
)
def test_numbers_come_from_tools_preserves_strict_investigator_spelling(
    text: str, result: dict[str, Any], expected: bool
) -> None:
    calls = [_FakeCall("account_summary", result)]
    assert numbers_come_from_tools(text, calls) is expected


_RICH_TOOL_RESULTS: list[dict[str, Any]] = [
    {
        "tool_name": "get_aml_summary",
        "result": {
            "status": "ok",
            "data": {
                "total_transactions_monitored": 1234567,
                "total_alerts": 164,
                "unique_flagged_accounts": 1234,
                "alert_rate_pct": 0.1734,
                "flagged_volume_usd_estimate_fx_v1": "14820450.01",
                "risk_score_stats": {
                    "avg_score": 0.873421,
                    "active_threshold": 0.0529,
                },
                "auto_locks_account": False,
                "drift_flagged": True,
            },
            "meta": {"source": "postgres", "latency_ms": 999},
        },
    },
    {
        "tool_name": "get_aml_trends",
        "result": {
            "status": "ok",
            "data": {
                "period_change_summary": {
                    "count_delta": -12,
                    "volume_delta_pct": -1.5,
                },
            },
            "meta": {"source": "postgres", "latency_ms": 888},
        },
    },
    {
        "tool_name": "get_top_flagged_rules",
        "result": {
            "status": "ok",
            "data": {
                "velocity_rules_ranking": [
                    {
                        "rule_id": "PASS_THROUGH",
                        "share_of_alerts_pct": 42.56,
                    }
                ],
                "parameters": {"ratio_range_pct": [80, 120]},
            },
            "meta": {"source": "postgres", "latency_ms": 777},
        },
    },
    {
        "tool_name": "get_aml_drift_and_network_overview",
        "result": {
            "status": "ok",
            "data": {
                "open_network_summary": {
                    "top_clusters": [{"cluster_id": "•••••••••441", "alert_count": 2}],
                },
            },
            "meta": {"source": "postgres", "latency_ms": 666},
        },
    },
    {
        "tool_name": "get_aml_summary",
        "result": {
            "status": "empty",
            "data": {"total_alerts": 7777},
            "meta": {"source": "postgres", "latency_ms": 555},
        },
    },
]


@pytest.mark.parametrize(
    "text",
    [
        # Vietnamese and English grouping (multi-group and 4-digit)
        "Giám sát 1.234.567 giao dịch, 1.234 tài khoản và **164** cảnh báo.",
        "Monitored 1,234,567 transactions across 1,234 accounts with 164 alerts.",
        "Tổng giá trị ước tính: $14,820,450.01 (hoặc 14.820.450,01 USD, làm tròn 14.820.450 USD).",
        "Space-grouped volume: 14 820 450,01 USD over 1 234 567 transactions.",
        # Decimals, percentages, ratio vs % and rounding
        "Tỷ lệ cảnh báo là 0,1734% (làm tròn 0,17% hoặc 0.17 phần trăm).",
        "Điểm trung bình 0.8734 (0,87 hay 87,3% / 87%), ngưỡng C1 là 0,0529 (5,29% / 5,3%).",
        "Luật PASS_THROUGH chiếm 42,56% (42.6% hoặc 43%), biên độ 80%–120%.",
        # Negative deltas expressed signed or unsigned with direction word
        "So với kỳ trước giảm 12 cảnh báo (-12), giá trị biến động -1,5% (giảm 1.5%).",
        "Decreased by 12 alerts (−1.5% volume change).",
        # Masked cluster ID grounded verbatim from tool
        "Cụm •••••••••441 có 2 cảnh báo mở.",
        # Non-fact ignores: ISO & VN dates, rule codes, legal refs, list ordinals
        (
            "1. Ngày 2026-11-30 (30/11/2026), quy chuẩn T1 và quyết định D-008, D-049.\n"
            "2. Theo Điều 9 khoản 2 Luật số 14/2022/QH15 và Thông tư 27/2025/TT-NHNN (LPCRT_2022/D9/K2).\n"
            "3. Xem Article 25, Clause 2, Section 4, Circular 27, Decision 11, Recommendation 10.\n"
            "4) Bước 1 kiểm tra mô hình aml-1/r02 (fx_v1), lần thứ 2 đối chiếu 1st và 2nd alerts.\n"
            "5. Step 2 reviews 164 alerts."
        ),
        # Legal article with letter suffix, Vietnamese codes (QĐ11/NĐ19), and heading ordinals
        (
            "### 1. Căn cứ pháp lý\n"
            "Căn cứ Điều 28a khoản 1, Mục 2, Chương 3, Phụ lục 1 "
            "(Art. 28a, Sec. 2, Para. 3, Appendix 1, QĐ11, NĐ19).\n"
            "## 2. Tóm tắt\n"
            "Có 164 tỷ lệ cần lưu ý: 0,17%."
        ),
    ],
)
def test_ungrounded_numbers_accepts_grounded_facts_and_non_fact_numbers(
    text: str,
) -> None:
    assert ungrounded_numbers(text, _RICH_TOOL_RESULTS) == []


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Invented plain numbers
        ("Hôm nay có 500 cảnh báo và 33 tài khoản.", ["500", "33"]),
        # Tool metadata latency_ms and failed/empty tool payloads never ground numbers
        ("Độ trễ là 999 và tổng từ tool rỗng là 7777.", ["999", "7777"]),
        # Booleans True/False must never ground 1 or 0
        ("Có 0 cảnh báo mở và 1 cụm mới.", ["0", "1"]),
        # Bad rounding / wrong precision / wrong sign
        ("Tỷ lệ cảnh báo là 0.18% (hoặc 0.2%).", ["0.18%", "0.2%"]),
        ("Điểm trung bình 0.9 và ngưỡng 0.06.", ["0.9", "0.06"]),
        ("Luật PASS_THROUGH chiếm 42%.", ["42%"]),
        ("Giá trị ước tính 14,820,451 USD.", ["14,820,451"]),
        ("Tỷ lệ là 17.34% thay vì 0.1734%.", ["17.34%"]),
        ("Điểm tăng -0.8734.", ["-0.8734"]),
        # Wrong unit / scale
        ("Ghi nhận 164% cảnh báo.", ["164%"]),
        ("Ghi nhận 164 phần trăm cảnh báo.", ["164 phần trăm"]),
        ("Ghi nhận 164 triệu cảnh báo.", ["164 triệu"]),
        ("Recorded 164 million alerts.", ["164 million"]),
        ("Volume is $14.8M or 500k USD.", ["14.8M", "500k"]),
        # Scientific notation not matching any tool value
        ("Có khoảng 1e2 giao dịch.", ["1e2"]),
        # Wrong masked ID digit
        ("Cụm •••••••••442 có 2 cảnh báo.", ["442"]),
        # Deduplicated in order of first appearance
        ("Có 500 cảnh báo; nhắc lại 500 và 600.", ["500", "600"]),
    ],
)
def test_ungrounded_numbers_reports_hallucinated_or_mismatched_values(
    text: str, expected: list[str]
) -> None:
    assert ungrounded_numbers(text, _RICH_TOOL_RESULTS) == expected


def test_ungrounded_numbers_extracts_embedded_numbers_from_tool_prose() -> None:
    tools = [
        {
            "rule_id": "RAPID_FAN_OUT",
            "exact_logic": "Từ 5 tài khoản nhận khác nhau trong 1 giờ; PASS_THROUGH từ 80% đến 120%.",
        }
    ]
    assert (
        ungrounded_numbers(
            "Luật RAPID_FAN_OUT kích hoạt từ 5 tài khoản trong 1 giờ; biên độ 80% đến 120%.",
            tools,
        )
        == []
    )
    assert ungrounded_numbers(
        "Luật RAPID_FAN_OUT kích hoạt từ 6 tài khoản.", tools
    ) == ["6"]


def test_times_and_dotted_legal_references_are_not_counts() -> None:
    text = (
        "Xem Điều 3.1, khoản 2.3 và Mục 1.2 lúc 14:30:52 hoặc 17:35. "
        "At 2026-11-16T14:30:52.123+07:00, see Section 2.3.1. Có 16 giao dịch."
    )
    assert ungrounded_numbers(text, []) == ["16"]


def test_ungrounded_numbers_with_empty_tools_still_ignores_non_facts() -> None:
    text = (
        "1. Ngày 2026-11-30 theo Điều 9 khoản 2 Luật 14/2022/QH15.\n"
        "2. Quy chuẩn T1, quyết định D-008, bảng fx_v1."
    )
    assert ungrounded_numbers(text, []) == []
    assert ungrounded_numbers("Có 42 cảnh báo ngày 2026-11-30.", []) == ["42"]
