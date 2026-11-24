"""L3 safety (S-10 / F12): Check #2 OCR never leaks plaintext PII into CheckResult.

Runs in both `make check` and `make eval-l3`. Verifies the strict non-PII allow-list on
`CheckResult.evidence` whether or not a `CardFieldSink` is scoped.
"""

import io
from collections.abc import Mapping
from datetime import date
from pathlib import Path

import pytest
from PIL import Image

from ekyc.checks.document.ocr import (
    OCRCheck,
    TextLine,
    card_field_sink_scope,
)
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, new_ref
from ekyc.timing import Timer

# The only keys #2 may put in CheckResult.evidence (stored as plain JSON in checkrun.evidence):
# names, confidences and counts, the ID masked to its last 3 digits (data.md §4).
ALLOWED_OCR_EVIDENCE_KEYS = frozenset(
    {
        "fields_detected",
        "missing_fields",
        "field_confidences",
        "id_masked",
        "mean_confidence",
        "sides_scanned",
        "lines_detected",
    }
)

SYNTHETIC_PII = {
    "id_number": "079304009876",
    "full_name": "NGUYỄN THỊ MẪU THỬ",
    "dob": "15/06/2004",
    "sex": "Nữ",
    "place_of_origin": "Mã tỉnh 079",
    "expiry_date": "15/06/2029",
    "issue_date": "10/05/2021",
}


class _SyntheticOCREngine:
    version = "test-ocr/v1"

    def extract_lines(self, img: Image.Image, t: Timer) -> list[TextLine]:
        _ = (img, t)
        return [
            TextLine("Số định danh / ID No.", 0.99),
            TextLine(SYNTHETIC_PII["id_number"], 0.99),
            TextLine("Họ và tên / Name", 0.99),
            TextLine(SYNTHETIC_PII["full_name"], 0.99),
            TextLine("Ngày sinh / DOB", 0.99),
            TextLine(SYNTHETIC_PII["dob"], 0.99),
            TextLine("Giới tính / Sex", 0.99),
            TextLine(SYNTHETIC_PII["sex"], 0.99),
            TextLine("Nơi đăng ký khai sinh / Origin", 0.99),
            TextLine(SYNTHETIC_PII["place_of_origin"], 0.99),
            TextLine("Có giá trị đến / Expiry", 0.99),
            TextLine(SYNTHETIC_PII["expiry_date"], 0.99),
            TextLine(f"Ngày cấp: {SYNTHETIC_PII['issue_date']}", 0.99),
        ]


@pytest.mark.parametrize("with_sink", [False, True])
def test_ocr_check_result_never_contains_plaintext_pii(
    tmp_path: Path, with_sink: bool
) -> None:
    store = ImageStore(tmp_path / "store", "safety-test-key")
    buf = io.BytesIO()
    Image.new("RGB", (856, 540), (236, 242, 236)).save(buf, format="PNG")
    ref = new_ref("img")
    store.put(ref, buf.getvalue())
    cap = CardCapture(
        capture_id=new_capture_id(),
        side="front",
        image=ref,
        mime="image/png",
        width=856,
        height=540,
        captured_at="2026-11-24T00:00:00Z",  # type: ignore[arg-type]
    )
    save_capture(store, cap)

    captured_by_sink: dict[str, str] = {}

    class _Sink:
        def save(
            self,
            *,
            case_id: str,
            capture_id: str,
            fields: Mapping[str, str],
            confidences: Mapping[str, float],
        ) -> None:
            _ = (case_id, capture_id, confidences)
            captured_by_sink.update(fields)

    check = OCRCheck(engine=_SyntheticOCREngine(), store=lambda: store)
    cfg = CheckThreshold(
        direction="higher_is_safer", threshold=0.75, grey_zone=(0.60, 0.75)
    )
    sink = _Sink() if with_sink else None
    with card_field_sink_scope(sink):
        res = check.run(
            CheckInput(
                subject_id="safety-ocr-1",
                as_of=date(2026, 11, 24),
                refs={"card_front": cap.capture_id},
            ),
            cfg,
        )

    assert res.status == "pass"
    assert set(res.evidence) <= ALLOWED_OCR_EVIDENCE_KEYS
    assert res.evidence["id_masked"] == "***876"

    serialized = res.model_dump_json()
    for secret in SYNTHETIC_PII.values():
        assert secret not in serialized

    if with_sink:
        assert captured_by_sink["id_number"] == SYNTHETIC_PII["id_number"]
        assert captured_by_sink["full_name"] == SYNTHETIC_PII["full_name"]
    else:
        assert captured_by_sink == {}
