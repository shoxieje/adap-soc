"""Table-driven tests for shared number matching and prose number provenance (VI and EN)."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from unicodedata import normalize

import pytest

from ekyc.agent.guardrails.numbers import (
    display_value,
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
                "business_date": "2026-11-30",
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
        # Grounded dates alongside rule codes, legal refs, and list ordinals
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


def test_million_and_billion_amounts_round_at_the_reported_precision() -> None:
    tools = [{"volume": 14_820_450, "net": -1_482_045_000, "prior_volume": 14_000_000}]
    assert (
        ungrounded_numbers(
            "14,8 triệu, 14.82 million, 15 triệu, -1,48 tỷ, -1.5 billion, 14M.", tools
        )
        == []
    )
    assert ungrounded_numbers(
        "14,9 triệu, 14.83 million, 14.8M, +1.5 billion.", tools
    ) == ["14,9 triệu", "14.83 million", "14.8M", "+1.5 billion"]
    too_precise = "0.01482045000000000000000000001 billion"
    assert ungrounded_numbers(too_precise, tools) == [too_precise]


def test_numbered_model_names_do_not_ground_alert_counts() -> None:
    assert ungrounded_numbers("Tham chiếu mô hình #12 và model #12.", []) == []
    assert ungrounded_numbers("Mô hình #12 có 12 cảnh báo (model #12).", []) == ["12"]
    assert ungrounded_numbers("Alert #12.", []) == ["12"]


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
    assert ungrounded_numbers(text, [{"date": "2026-11-16"}]) == ["16"]


def test_empty_tools_reject_dates_and_counts_but_ignore_non_facts() -> None:
    text = (
        "1. Ngày 2026-11-30 theo Điều 9 khoản 2 Luật 14/2022/QH15.\n"
        "2. Quy chuẩn T1, quyết định D-008, bảng fx_v1."
    )
    assert ungrounded_numbers(text, []) == ["2026-11-30"]
    assert ungrounded_numbers("Có 42 cảnh báo ngày 2026-11-30.", []) == [
        "42",
        "2026-11-30",
    ]


@pytest.mark.parametrize(
    "day",
    [
        "2023-04-17",
        "17/04/2023",
        "17/4/2023",
        "ngày 17 tháng 4 năm 2023",
        "April 17, 2023",
        "Apr 17 2023",
        "17 April 2023",
    ],
)
def test_date_formats_require_the_same_calendar_day(day: str) -> None:
    answer = f"Có 50 cảnh báo vào {day}."
    assert ungrounded_numbers(
        answer, [{"business_date": date(2023, 4, 16), "total_alerts": 50}]
    ) == [day]
    assert (
        ungrounded_numbers(
            answer, [{"business_date": date(2023, 4, 17), "total_alerts": 50}]
        )
        == []
    )


def test_returned_range_includes_its_interior_and_empty_tool_metadata() -> None:
    result = {
        "status": "empty",
        "data": {},
        "meta": {
            "available_date_range": {
                "start_date": "2024-02-28",
                "end_date": "2024-03-01",
            },
        },
    }
    assert ungrounded_numbers(
        "Từ 28/2/2024 qua 29/2/2024 đến 1/3/2024, rồi 2/3/2024.", [result]
    ) == ["2/3/2024"]


def test_series_and_legal_dates_are_grounded_without_inferring_a_range() -> None:
    tools = [
        {"series": [{"date": "2024-02-27"}, {"date": "2024-02-29"}]},
        {"effective_date": "2024-03-01"},
        {"text": normalize("NFD", "Có hiệu lực từ ngày 15 tháng 3 năm 2024.")},
    ]
    assert ungrounded_numbers(
        "2024-02-27, 2024-02-28, 2024-02-29, 2024-03-01, 2024-03-15.", tools
    ) == ["2024-02-28"]
    assert ungrounded_numbers("Có 15, 3, 27 và 2024 cảnh báo.", tools) == [
        "15",
        "3",
        "27",
        "2024",
    ]


@pytest.mark.parametrize(
    "source",
    [
        {"doc_number": "14/2022/QH15"},
        {"issued": "2022-11-15"},
    ],
)
def test_legal_document_year_and_effective_date_ground_localized_citation(
    source: dict[str, str],
) -> None:
    evidence = [{"status": "ok", "data": {**source, "effective_from": "2023-03-01"}}]
    assert (
        ungrounded_numbers("Luật PCRT 2022 có hiệu lực từ 01/03/2023.", evidence) == []
    )
    assert ungrounded_numbers(
        "Luật PCRT 2021 có hiệu lực từ 02/03/2023.", evidence
    ) == [
        "2021",
        "02/03/2023",
    ]


def test_user_turn_can_ground_a_date_and_cannot_ground_a_count() -> None:
    assert ungrounded_numbers(
        "Không có dữ liệu cho 2024-02-29. Có 29 cảnh báo.",
        [],
        user_text="29/2/2024 có 29 cảnh báo à?",
    ) == ["29"]


def test_invalid_calendar_date_cannot_be_grounded_by_user_text() -> None:
    assert ungrounded_numbers("Ngày 2023-02-29.", [], user_text="2023-02-29") == [
        "2023-02-29"
    ]


def test_verbatim_decimal_with_six_fractional_digits_is_one_number() -> None:
    evidence = [{"units": "194.453500"}]
    assert ungrounded_numbers("Amount: 194.453500 BTC.", evidence) == []
    assert ungrounded_numbers("Amount: 194.453501 BTC.", evidence) == ["194.453501"]


def test_model_checksum_does_not_contain_a_numeric_claim() -> None:
    checksum = "69" + "afe" * 20 + "00"
    evidence = [{"model_sha256": checksum, "threshold": "0.05291630327701569"}]
    assert (
        ungrounded_numbers(
            f"model_sha256\n{checksum}\nthreshold\n0.05291630327701569", evidence
        )
        == []
    )
    assert ungrounded_numbers("69 alerts.", evidence) == ["69"]


@pytest.mark.parametrize(
    ("raw", "shown"),
    [
        (0.31897677, 0.319),
        (0.99811161, 0.9981),
        (0.05291630327701569, 0.05292),
        (0.1398, 0.1398),
        (45.6789, 45.68),
        (456.789, 456.8),
        (12345.678, 12346),
        (0.0, 0.0),
        ("6035579638.46", "6035579638"),
        ("20107.99", "20108"),
        ("133.30", "133.30"),
        ("0012", "0012"),
        ("2026-11-29", "2026-11-29"),
        (482773, 482773),
        (True, True),
    ],
)
def test_display_value_rounds_what_the_model_reads(raw: object, shown: object) -> None:
    assert display_value(raw) == shown
    assert type(display_value(raw)) is type(shown)


def test_display_rounded_figures_stay_grounded_in_the_raw_result() -> None:
    data: dict[str, object] = {
        "avg_score": 0.31897677,
        "max_score": 0.99811161,
        "active_threshold": 0.05291630327701569,
        "flagged_volume_usd_estimate_fx_v1": "6035579638.46",
        "alert_rate_pct": 0.13981,
    }
    raw = {"status": "ok", "data": data}
    shown = {k: display_value(v) for k, v in data.items()}
    text = (
        f"Điểm TB {str(shown['avg_score']).replace('.', ',')}, cao nhất 0,9981, "
        f"ngưỡng 0,05292, giá trị 6.035.579.638 USD, tỷ lệ 0,1398%."
    )
    assert ungrounded_numbers(text, [raw]) == []
