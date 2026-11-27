"""Triton Python Backend for Check #3: CCCDRules (CPU-only deterministic rules).

Python 3.10+ compatible. Matches `backend/ekyc/checks/document/rules.py`.
"""

from __future__ import annotations

import json
import re
import unicodedata
from datetime import date, datetime
from typing import Any

import numpy as np

try:
    import triton_python_backend_utils as pb_utils
except ImportError:
    pb_utils = None

PROVINCE_CODES = frozenset(
    {
        "001", "002", "004", "006", "008", "010", "011", "012", "014", "015",
        "017", "019", "020", "022", "024", "025", "026", "027", "030", "031",
        "033", "034", "035", "036", "037", "038", "040", "042", "044", "045",
        "046", "048", "049", "051", "052", "054", "056", "058", "060", "062",
        "064", "066", "067", "068", "070", "072", "074", "075", "077", "079",
        "080", "082", "083", "084", "086", "087", "089", "091", "092", "093",
        "094", "095", "096",
    }
)
SEX_OFFSET = {"nam": 0, "male": 0, "m": 0, "nữ": 1, "nu": 1, "female": 1, "f": 1}
NO_EXPIRY = "không thời hạn"
ID_FORMAT = re.compile(r"[0-9]{12}")
REQUIRED = ("id_number", "dob", "sex", "expiry_date")
EXPIRED = "EXPIRED_DOCUMENT"


def clean(text: str) -> str:
    """NFC (OCR may return decomposed 'Nữ'), no zero-width spaces, trimmed."""
    return unicodedata.normalize("NFC", text).replace("\u200b", "").strip()


def parse_date(text: str) -> date | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _age(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def violations(
    id_number: str, dob: date, sex_offset: int, expiry: date | None, today: date
) -> list[str]:
    if not ID_FORMAT.fullmatch(id_number):
        return ["INVALID_ID_FORMAT"]
    reasons: list[str] = []
    if id_number[:3] not in PROVINCE_CODES:
        reasons.append("INVALID_PROVINCE_CODE")
    if dob > today or not 1900 <= dob.year <= 2099:
        reasons.append("INVALID_DOB")
    else:
        if id_number[4:6] != f"{dob.year % 100:02d}":
            reasons.append("BIRTH_YEAR_MISMATCH")
        century = 0 if dob.year < 2000 else 2
        if int(id_number[3]) != century + sex_offset:
            reasons.append("CENTURY_SEX_MISMATCH")
    if expiry is not None and expiry < today:
        reasons.append(EXPIRED)
    if expiry is None and _age(dob, today) < 60:
        reasons.append("EXPIRY_AGE_MISMATCH")
    return reasons


def evaluate_rules(
    fields: dict[str, str], as_of_iso: str
) -> tuple[str, float, list[str], dict[str, Any]]:
    """Run Check #3 CCCDRules; returns (status, score_or_-1, reasons, evidence)."""
    try:
        today = date.fromisoformat(as_of_iso)
    except ValueError:
        return "error", -1.0, ["INVALID_AS_OF"], {}

    f = {k: clean(str(fields.get(k, ""))) for k in REQUIRED}
    f["id_number"] = "".join(f["id_number"].split())
    dob = parse_date(f["dob"])
    no_expiry = f["expiry_date"].lower() == NO_EXPIRY
    expiry = None if no_expiry else parse_date(f["expiry_date"])
    sex_offset = SEX_OFFSET.get(f["sex"].lower())
    missing = [k for k in REQUIRED if not f[k]]
    unreadable = [
        k
        for k, bad in (
            ("dob", dob is None),
            ("sex", sex_offset is None),
            ("expiry_date", expiry is None and not no_expiry),
        )
        if bad and k not in missing
    ]

    reasons: list[str] = []
    if missing:
        reasons.append("MISSING_FIELD")
    if unreadable:
        reasons.append("UNREADABLE_FIELD")

    if reasons or dob is None or sex_offset is None:
        return "error", -1.0, reasons, {"missing": missing, "unreadable": unreadable}

    reasons = violations(f["id_number"], dob, sex_offset, expiry, today)
    if not reasons:
        status, score = "pass", 1.0
    elif reasons == [EXPIRED]:
        status, score = "fail", 0.0
    else:
        status, score = "hard_fail", 0.0
    evidence = {"id_masked": "***" + f["id_number"][-3:]}
    return status, score, reasons, evidence


def _extract_str(tensor: Any) -> str:
    if tensor is None:
        return ""
    arr = tensor.as_numpy().reshape(-1)
    if arr.size == 0:
        return ""
    val = arr[0]
    if isinstance(val, (bytes, bytearray, np.bytes_)):
        return bytes(val).decode("utf-8")
    return str(val)


class TritonPythonModel:
    """Triton Python backend entrypoint for `rules`."""

    def initialize(self, args: dict[str, Any]) -> None:  # noqa: ARG002
        return None

    def execute(self, requests: list[Any]) -> list[Any]:
        if pb_utils is None:
            raise RuntimeError("triton_python_backend_utils is not available")

        responses = []
        for request in requests:
            raw_fields = _extract_str(
                pb_utils.get_input_tensor_by_name(request, "fields_json")
            )
            as_of_iso = _extract_str(pb_utils.get_input_tensor_by_name(request, "as_of"))
            try:
                fields = json.loads(raw_fields) if raw_fields else {}
                if not isinstance(fields, dict):
                    fields = {}
            except json.JSONDecodeError:
                fields = {}

            status, score, reasons, evidence = evaluate_rules(fields, as_of_iso)
            out_tensors = [
                pb_utils.Tensor(
                    "status", np.array([status.encode("utf-8")], dtype=np.object_)
                ),
                pb_utils.Tensor("score", np.array([score], dtype=np.float32)),
                pb_utils.Tensor(
                    "reasons_json",
                    np.array([json.dumps(reasons).encode("utf-8")], dtype=np.object_),
                ),
                pb_utils.Tensor(
                    "evidence_json",
                    np.array([json.dumps(evidence).encode("utf-8")], dtype=np.object_),
                ),
            ]
            responses.append(pb_utils.InferenceResponse(output_tensors=out_tensors))
        return responses

    def finalize(self) -> None:
        return None
