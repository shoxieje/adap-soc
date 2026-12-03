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


def test_alert_evidence_vouches_for_hit_legal_refs_and_known_shap_reasons() -> None:
    from types import SimpleNamespace

    from app.api.routes.cases import _alert_evidence

    alert = SimpleNamespace(
        velocity_rule_hits=["PASS_THROUGH"],
        explanation={
            "items": [
                {"contributions": [{"feature": "from_out_degree"}, {"feature": "nope"}]}
            ]
        },
    )
    evidence = _alert_evidence(alert)  # type: ignore[arg-type]
    assert evidence.labels == {
        "PASS_THROUGH": "Chuyển tiếp",
        "from_out_degree": "Số giao dịch đã gửi (tài khoản gửi)",
    }

    assert evidence.reason_codes == {"from_out_degree": "TXN_COUNT"}
    assert list(evidence.rule_legal_refs) == ["PASS_THROUGH"]
    assert [ref.ref for ref in evidence.rule_legal_refs["PASS_THROUGH"]] == [
        "LPCRT_2022/D28/K1"
    ]


def test_case_trace_id_prefers_run_trace_then_decision_or_alert_trace() -> None:
    from datetime import UTC
    from types import SimpleNamespace

    from app.api.routes.cases import CasePage, _case_trace_id

    assert "trace_id" in CasePage.model_fields

    class FakeResult:
        def __init__(self, value: str | None) -> None:
            self._value = value

        def first(self) -> str | None:
            return self._value

    class FakeSession:
        def __init__(self, values: list[str | None]) -> None:
            self._values = list(values)

        def exec(self, _stmt: object) -> FakeResult:
            return FakeResult(self._values.pop(0))

    onb = SimpleNamespace(kind="onboarding", case_id="onb-1")
    assert _case_trace_id(FakeSession(["tr-1"]), onb, None) == "tr-1"  # type: ignore[arg-type]
    assert _case_trace_id(FakeSession([None, "tr-dec"]), onb, None) == "tr-dec"  # type: ignore[arg-type]
    assert _case_trace_id(FakeSession([None, None]), onb, None) is None  # type: ignore[arg-type]

    aml = SimpleNamespace(kind="transaction_alert", case_id="aml-1")
    # the alert's own replay-day trace, not a day trace looked up by date across runs
    alert = SimpleNamespace(
        window_start=datetime(2022, 9, 7, 0, 0, tzinfo=UTC), trace_id="tr-day"
    )
    assert _case_trace_id(FakeSession(["tr-inv"]), aml, alert) == "tr-inv"  # type: ignore[arg-type]
    assert _case_trace_id(FakeSession([None]), aml, alert) == "tr-day"  # type: ignore[arg-type]
    assert _case_trace_id(FakeSession([]), aml, None) is None  # type: ignore[arg-type]


def test_standardize_transaction_and_shown_alert_convert_to_usd_and_utc() -> None:
    from datetime import UTC, timedelta

    from app.bank import Seen, shown_alert, standardize_transaction
    from ekyc.contracts.alert import Alert

    s = Seen(
        until=datetime(2022, 9, 8, 0, 0),
        offset_days=1540,
        run_id="run-1",
    )
    out = standardize_transaction(
        txn_id="99",
        at="2022-09-07T10:30:00",
        from_account="A",
        to_account="B",
        amount="10540",
        currency="Yen",
        payment_format="Wire",
        s=s,
    )
    assert out.amount_usd == Decimal("100.00")
    assert out.at == datetime(2022, 9, 7, 10, 30, tzinfo=UTC) + timedelta(days=1540)
    assert out.at.tzinfo == UTC

    alert = Alert(
        alert_id="a-1",
        account_id="A",
        window_start=datetime(2022, 9, 7, 0, 0),
        window_end=datetime(2022, 9, 8, 0, 0),
        score=0.9,
        threshold=0.5,
        transaction_ids=["1"],
        opened_at=datetime(2022, 9, 8, 0, 0),
    )
    shifted = shown_alert(alert, s)
    assert shifted.window_start == datetime(2022, 9, 7, 0, 0, tzinfo=UTC) + timedelta(
        days=1540
    )
    assert shifted.window_end == datetime(2022, 9, 8, 0, 0, tzinfo=UTC) + timedelta(
        days=1540
    )
    assert shifted.opened_at == datetime(2022, 9, 8, 0, 0, tzinfo=UTC) + timedelta(
        days=1540
    )
