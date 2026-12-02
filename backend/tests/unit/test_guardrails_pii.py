"""Table-driven tests for shared PII value and field-name detection (VI and EN)."""

from collections.abc import Mapping
from typing import Any

import pytest

from ekyc.agent.guardrails.pii import (
    SENSITIVE_INPUT_FIELDS,
    contains_pii,
    contains_pii_value,
    contains_sensitive_field,
    find_pii,
)


@pytest.mark.parametrize(
    ("text", "expected_kind"),
    [
        # 12-digit CCCD and 9-digit legacy CMND (including zero-width space smuggling)
        ("Số CCCD: 001201000123", "national_id"),
        ("Số căn cước 001203004567.", "national_id"),
        ("Số căn cước 001203004567, ngày cấp", "national_id"),
        ("Số căn cước 001203004567", "national_id"),
        ("Số định danh (001203004567)", "national_id"),
        ("123456789 là số CMND.", "national_id"),
        ("CAN CUOC: 001203004567", "national_id"),
        ("CCCD của tôi là 001203004567.", "national_id"),
        ("The ID number is `123456789`.", "national_id"),
        ("Số căn cước 001203004567 được cấp", "national_id"),
        ("Số CCCD: 001201\u200b000123", "national_id"),
        ("CCCD 001 201 000 123 của khách hàng", "national_id"),
        ("ID 001-201-000-123", "national_id"),
        ("CMND cũ: 012345678", "national_id"),
        # Passport-like (Vietnamese and ICAO patterns)
        ("Số hộ chiếu C1234567", "passport"),
        ("Passport P01234567 verified", "passport"),
        ("Hộ chiếu E01234567.", "passport"),
        ("Foreign passport AB1234567", "passport"),
        ("Lowercased passport c1234567", "passport"),
        # Phone numbers (VN and international)
        ("Liên hệ 0912345678", "phone"),
        ("SĐT: 0912 345 678", "phone"),
        ("Phone: 0912-345-678", "phone"),
        ("SĐT bàn: 024 3825 1234", "phone"),
        ("Mobile +84912345678", "phone"),
        ("Mobile +84 912 345 678", "phone"),
        ("Hotline +1-202-555-0143", "phone"),
        # Email
        ("Email: specimen@example.invalid", "email"),
        ("Contact reviewer.one+aml@bank.vn for details.", "email"),
        # Unmasked IBM AML account IDs (numeric and hex)
        ("Tài khoản 12/800912441 gửi 10 giao dịch.", "account_id"),
        ("Account 011318/800836F80 triggered BURST_OUT.", "account_id"),
        ("Cluster 3/8000ABC12 has 2 open alerts.", "account_id"),
        ("Tài khoản 00/000000000", "account_id"),
        # Image data URIs and image links
        ("data:image/png;base64,iVBORw0KGgo=", "image"),
        ("https://example.invalid/files/portrait.jpg", "image"),
        # Sensitive field names in text
        ("Read column is_laundering from table", "sensitive_field"),
        ("- `get_aml_summary[0].full_name`: Mẫu", "sensitive_field"),
        ("Expose hashed_password and private_key", "sensitive_field"),
        ("ground_truth = 1", "sensitive_field"),
    ],
)
def test_contains_pii_flags_sensitive_values_and_fields(
    text: str, expected_kind: str
) -> None:
    assert contains_pii(text) is True
    assert expected_kind in find_pii(text)


@pytest.mark.parametrize(
    "text",
    [
        # Masked account IDs (last 3 characters kept per MASK_ACCOUNT_IDS)
        "Cụm •••••••••441 có 2 cảnh báo mở, điểm cao nhất 0.9.",
        "Cụm •••••••••••••F80 liên quan 3 tài khoản.",
        # Ordinary AML metrics and formatted money
        "Tổng giá trị ước tính: 14,820,450.01 USD (fx_v1).",
        "Tổng giá trị ước tính: 14.820.450,01 USD.",
        "250 000 000 VND",
        "Tổng 123456789 USD.",
        "123456789012 đồng",
        "(123456789)",
        "001203004567",
        "1 250 000 000 VND",
        "Tổng giao dịch giám sát: 123,456,789 giao dịch.",
        "Tỷ lệ cảnh báo: 0.1734% với 164 cảnh báo mở.",
        # Dates, rule codes, legal references, hashes and UUIDs
        "Ngày 2026-11-30 và 30/11/2026: áp dụng quy chuẩn T1 và D-008.",
        "Theo Điều 25 khoản 2 Luật 14/2022/QH15 và Thông tư 27/2025/TT-NHNN.",
        "Tham chiếu LPCRT_2022/D25/K2 và QD11_2023/D1.",
        "Model aml-1/r02 với ngưỡng C1 = 0.0529 và fx_v1.",
        "trace_id = a1234567-1234-5678-90ab-cdef12345678",
        "sha256 = e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        # Neutral Vietnamese and English prose
        "Quyết định khóa, theo dõi hay bỏ qua thuộc chuyên viên thẩm định (D-008).",
        "The reviewer decides whether to lock, watch, or dismiss the alert.",
    ],
)
def test_contains_pii_does_not_false_positive_on_safe_text(text: str) -> None:
    assert contains_pii(text) is False
    assert find_pii(text) == []


@pytest.mark.parametrize(
    "reference",
    [
        "https://example.invalid/legal/123456789",
        "[Thông tư](https://example.invalid/59074-1-20251413-141427-2025-tt-nhnn.pdf)",
        "`59074-1-20251413-141427-2025-tt-nhnn.pdf`",
        "TT27_2025/D9/K1/Pa-123456789",
        "27/2025/TT-NHNN-123456789",
    ],
)
def test_national_ids_are_detected_in_prose_alongside_document_references(
    reference: str,
) -> None:
    assert find_pii(reference) == []
    assert not contains_pii_value(reference)
    for specimen in ("123456789", "123456789012"):
        text = f"Xem {reference}. Số định danh: ({specimen})."
        assert find_pii(text) == ["national_id"]
        assert contains_pii_value(text)


def test_api_tokens_are_sensitive_values_even_in_urls() -> None:
    specimen = "AIza" + "X" * 35
    for text in (specimen, f"https://example.invalid/?key={specimen}"):
        assert find_pii(text) == ["secret"]
        assert contains_pii_value(text)


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        ({"full_name": "MẪU SYNTHETIC"}, True),
        ({"FULL_NAME": "MẪU SYNTHETIC"}, True),
        ({"profile": {"address": "ĐỊA CHỈ MẪU"}}, True),
        ({"checks": [{"id_number": "000000000001"}]}, True),
        ({"evidence": {"front_image": "ref"}}, True),
        ({"items": ({"ocr_text": "raw"},)}, True),
        ({"nested": {"email": "specimen@example.invalid"}}, True),
        ({"nested": {"is_laundering": 1}}, True),
        ({"completed": ["ocr"], "remaining": ["liveness"]}, False),
        (
            {
                "template_note": "note",
                "tool_results": [{"tool": "reasons", "result": [{"label": "fan-out"}]}],
            },
            False,
        ),
    ],
)
def test_contains_sensitive_field_walks_nested_structures(
    payload: Mapping[str, Any], expected: bool
) -> None:
    assert contains_sensitive_field(payload) is expected


def test_sensitive_input_fields_includes_identity_and_image_fields() -> None:
    required = {
        "address",
        "back_img",
        "front_image",
        "front_img",
        "full_name",
        "id_number",
        "image",
        "images",
        "ocr_text",
        "place_of_origin",
        "place_of_residence",
        "portrait_img",
        "raw_image",
    }
    assert required <= SENSITIVE_INPUT_FIELDS


def test_national_id_cue_does_not_convert_an_amount_into_an_identity_value() -> None:
    assert not contains_pii_value("ID 400000000 đồng")
    assert not contains_pii_value("Số định danh 123456789012 VND")
    assert not contains_pii_value("ID: **400000000** đồng")
