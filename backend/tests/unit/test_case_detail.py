"""Unit tests for staff case-detail helpers: ID masking, card fields, checks and alert txns."""

from datetime import datetime
from decimal import Decimal

import pandas as pd

from app.alert_store import MAX_ALERT_TRANSACTIONS, build_transaction_lookup
from app.api.routes.cases import build_case_checks, build_case_fields, mask_id_number
from app.models import CheckRun


def test_mask_id_number_hides_everything_but_last_three_digits() -> None:
    assert mask_id_number("000000000123") == "•••••••••123"
    assert mask_id_number("0792 0300 1234") == "•••••••••234"
    assert mask_id_number("123") == "•••"
    assert mask_id_number("") == ""


def test_build_case_fields_maps_vietnamese_labels_corrections_and_masks_id() -> None:
    raw_id = "000099000123"
    corrected_id = "000099000456"
    pairs = {
        "id_number": (raw_id, corrected_id),
        "full_name": ("NGUYEN VAN MAU", "NGUYỄN VĂN MẪU"),
        "dob": ("01/01/2000", None),
        "sex": ("Nam", None),
        "place_of_origin": ("Hà Nội", None),
        "place_of_residence": ("TP. Hồ Chí Minh", None),
        "expiry_date": ("01/01/2040", None),
        "custom_extra": ("abc", None),
    }

    fields = build_case_fields(pairs)
    by_key = {f.key: f for f in fields}

    assert [f.key for f in fields] == [
        "id_number",
        "full_name",
        "dob",
        "sex",
        "place_of_origin",
        "place_of_residence",
        "expiry_date",
        "custom_extra",
    ]
    assert by_key["id_number"].label == "Số CCCD"
    assert by_key["id_number"].read == "•••••••••123"
    assert by_key["id_number"].value == "•••••••••456"
    assert by_key["full_name"].label == "Họ và tên"
    assert by_key["full_name"].read == "NGUYEN VAN MAU"
    assert by_key["full_name"].value == "NGUYỄN VĂN MẪU"
    assert by_key["dob"].label == "Ngày sinh"
    assert by_key["dob"].read == "01/01/2000" and by_key["dob"].value == "01/01/2000"
    assert by_key["sex"].label == "Giới tính"
    assert by_key["place_of_origin"].label == "Quê quán"
    assert by_key["place_of_residence"].label == "Nơi thường trú"
    assert by_key["expiry_date"].label == "Có giá trị đến"
    assert by_key["custom_extra"].label == "custom_extra"
    dumped = str([f.model_dump() for f in fields])
    assert raw_id not in dumped and corrected_id not in dumped


def test_build_case_checks_loads_grey_zone_from_thresholds_yaml() -> None:
    runs = [
        CheckRun(
            case_id="c-1",
            source="app",
            trace_id="t-1",
            check_name="face_match",
            input_refs={},
            input_hash="h",
            status="grey",
            score=0.25,
            direction="higher_is_safer",
            threshold=0.2925,
            reasons=["FACE_GREY"],
            evidence={},
            model_version="face/v1",
            latency_ms=10,
            timings_ms={},
            cold_start=False,
            content_hash="c",
        ),
        CheckRun(
            case_id="c-1",
            source="app",
            trace_id="t-1",
            check_name="quality_gate",
            input_refs={},
            input_hash="h",
            status="pass",
            score=0.9,
            direction="higher_is_safer",
            threshold=0.5,
            reasons=[],
            evidence={},
            model_version="qg/v1",
            latency_ms=5,
            timings_ms={},
            cold_start=False,
            content_hash="c",
        ),
    ]

    checks = build_case_checks(runs)
    assert [c.check for c in checks] == ["quality_gate", "face_match"]
    assert checks[0].grey_zone is None
    assert checks[1].grey_zone == (0.1928, 0.2925)
    assert checks[1].reasons == ["FACE_GREY"]


def test_transaction_lookup_preserves_exact_decimals_and_caps_at_fifty() -> None:
    rows = [
        {
            "txn_id": str(i),
            "at": datetime(2022, 9, 7, 10, i % 60),
            "from_account": "01/A1",
            "to_account": f"02/B{i}",
            "amount_paid": "12345.6700" if i == 0 else f"{i}.0000001",
            "payment_currency": "US Dollar",
            "amount_received": "0.0000005" if i == 0 else f"{i}.50",
            "receiving_currency": "Bitcoin",
            "payment_format": "ACH",
        }
        for i in range(60)
    ]
    lookup = build_transaction_lookup(pd.DataFrame(rows))

    extracted = lookup([str(i) for i in range(60)])
    assert len(extracted) == MAX_ALERT_TRANSACTIONS == 50
    assert extracted[0] == {
        "id": "0",
        "at": "2022-09-07T10:00:00",
        "from_account": "01/A1",
        "to_account": "02/B0",
        "amount_paid": "12345.6700",
        "currency_paid": "US Dollar",
        "amount_received": "0.0000005",
        "currency_received": "Bitcoin",
        "format": "ACH",
    }
    assert Decimal(extracted[1]["amount_paid"]) == Decimal("1.0000001")


def test_alert_labels_name_rules_and_shap_features_in_vietnamese() -> None:
    from types import SimpleNamespace

    from app.api.routes.cases import _alert_labels

    alert = SimpleNamespace(
        velocity_rule_hits=["PASS_THROUGH"],
        explanation={
            "items": [
                {"contributions": [{"feature": "from_out_degree"}, {"feature": "nope"}]}
            ]
        },
    )
    labels = _alert_labels(alert)  # type: ignore[arg-type]
    assert labels == {
        "PASS_THROUGH": "Chuyển tiếp",
        "from_out_degree": "Số giao dịch đã gửi (tài khoản gửi)",
    }
