"""Check #3: CCCD ID-number structure and cross-field rules (architecture §4.1).

No official checksum exists. The rules check the structure from Circular 59/2021/TT-BCA and that
the number agrees with the OCR'd date of birth and sex, and that the card has not expired.

A contradiction is `hard_fail` (policy R1). An expired card on its own is `fail` (R6, AMBER): it
is what an honest applicant who has not renewed shows, not evidence of fraud. A field that is
missing or cannot be read (a date in an unknown format, an unknown sex value) is `error`, and
policy R1b asks for a retake of the card.

Dates are checked against `CheckInput.as_of`, the day of the capture, never the clock.
"""

import re
import time
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

from ekyc.contracts.check import CheckInput, CheckResult, CheckStatus
from ekyc.contracts.thresholds import CheckThreshold

# Birth-registration province codes, the 63 provinces before the 2025 merger. Cards keep the
# code they were issued with.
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
)  # fmt: skip
SEX_OFFSET = {"nam": 0, "male": 0, "m": 0, "nữ": 1, "nu": 1, "female": 1, "f": 1}
NO_EXPIRY = "không thời hạn"  # printed on a card issued from age 60
ID_FORMAT = re.compile(
    r"[0-9]{12}"
)  # ASCII digits only; str.isdigit() accepts "²" and "٣"
REQUIRED = ("id_number", "dob", "sex", "expiry_date")
MODEL_VERSION = "cccd-rules-v1"
# not a contradiction between fields: alone, it makes the result `fail`, not `hard_fail`
EXPIRED = "EXPIRED_DOCUMENT"


def clean(text: str) -> str:
    """NFC (OCR may return decomposed "Nữ"), no zero-width spaces, trimmed."""
    return unicodedata.normalize("NFC", text).replace("​", "").strip()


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
    """Every rule the fields break, as reason codes. Empty list = all rules hold.

    `expiry` None means the card does not expire.
    """
    if not ID_FORMAT.fullmatch(id_number):
        return ["INVALID_ID_FORMAT"]
    reasons = []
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


@dataclass(frozen=True)
class CCCDRules:
    """Deterministic: the same fields and `as_of` give the same result."""

    name: str = "cccd_rules"
    number: int = 3

    def run(self, inp: CheckInput, cfg: CheckThreshold) -> CheckResult:
        start = time.perf_counter()
        f = {k: clean(inp.fields.get(k, "")) for k in REQUIRED}
        f["id_number"] = "".join(f["id_number"].split())  # OCR may group the digits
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
        status: CheckStatus
        score: float | None
        evidence: dict[str, object]
        reasons = []
        if missing:
            reasons.append("MISSING_FIELD")
        if unreadable:
            reasons.append("UNREADABLE_FIELD")
        # dob/sex None always means a reason above; the test narrows the types
        if reasons or dob is None or sex_offset is None:
            status, score = "error", None
            evidence = {"missing": missing, "unreadable": unreadable}
        else:
            reasons = violations(f["id_number"], dob, sex_offset, expiry, inp.as_of)
            if not reasons:
                status, score = "pass", 1.0
            elif reasons == [EXPIRED]:
                status, score = "fail", 0.0
            else:
                status, score = "hard_fail", 0.0
            evidence = {"id_masked": "***" + f["id_number"][-3:]}
        return CheckResult(
            check=self.name,
            score=score,
            direction=cfg.direction,
            threshold=cfg.threshold,
            grey_zone=cfg.grey_zone,
            status=status,
            reasons=reasons,
            evidence=evidence,
            model_version=MODEL_VERSION,
            latency_ms=int((time.perf_counter() - start) * 1000),
        )
