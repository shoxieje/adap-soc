"""Check #3 CCCD rules. All ID numbers are synthetic."""

import unicodedata
from datetime import date

import pytest

from ekyc.checks.document.rules import CCCDRules
from ekyc.contracts.check import CheckInput
from ekyc.contracts.thresholds import CheckThreshold

CFG = CheckThreshold(direction="higher_is_safer", threshold=None)
TODAY = date(2026, 11, 18)
CHECK = CCCDRules()
# 079 = HCMC, 3 = female born 2000-2099, 04 = born 2004
VALID = {
    "id_number": "079304000123",
    "dob": "15/06/2004",
    "sex": "Nữ",
    "expiry_date": "15/06/2029",
}


def run(**changes: str) -> tuple[str, list[str], dict[str, object]]:
    fields = {**VALID, **changes}
    r = CHECK.run(CheckInput(subject_id="case-1", as_of=TODAY, fields=fields), CFG)
    return r.status, r.reasons, r.evidence


def test_a_consistent_card_passes() -> None:
    assert run()[:2] == ("pass", [])


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"id_number": "07930400012"}, "INVALID_ID_FORMAT"),
        ({"id_number": "07930400012a"}, "INVALID_ID_FORMAT"),
        ({"id_number": "079²04000123"}, "INVALID_ID_FORMAT"),
        ({"id_number": "079٣04000123"}, "INVALID_ID_FORMAT"),
        ({"id_number": "０７９３０４０００１２３"}, "INVALID_ID_FORMAT"),
        ({"id_number": "003304000123"}, "INVALID_PROVINCE_CODE"),
        ({"id_number": "079305000123"}, "BIRTH_YEAR_MISMATCH"),
        ({"sex": "Nam"}, "CENTURY_SEX_MISMATCH"),
        ({"dob": "15/06/1904"}, "CENTURY_SEX_MISMATCH"),
        ({"dob": "01/01/2027"}, "INVALID_DOB"),
        ({"id_number": "079399000123", "dob": "01/01/1899"}, "INVALID_DOB"),
    ],
)
def test_a_rule_violation_is_a_hard_fail(changes: dict[str, str], reason: str) -> None:
    status, reasons, _ = run(**changes)
    assert status == "hard_fail"
    assert reason in reasons


def test_an_expired_card_alone_is_a_fail_not_a_hard_fail() -> None:
    """An honest applicant who has not renewed: AMBER (R6), not RED (R1)."""
    assert run(expiry_date="17/11/2026")[:2] == ("fail", ["EXPIRED_DOCUMENT"])


def test_an_expired_card_with_a_contradiction_is_still_a_hard_fail() -> None:
    status, reasons, _ = run(sex="Nam", expiry_date="17/11/2026")
    assert status == "hard_fail"
    assert reasons == ["CENTURY_SEX_MISMATCH", "EXPIRED_DOCUMENT"]


def test_expiry_is_checked_against_the_capture_day_not_the_clock() -> None:
    """A card valid on the day it was captured stays valid when the case is rerun."""
    inp = CheckInput(subject_id="case-1", as_of=date(2026, 11, 17), fields=VALID)
    expiring = inp.model_copy(update={"fields": VALID | {"expiry_date": "17/11/2026"}})
    assert CHECK.run(expiring, CFG).status == "pass"


def test_female_is_not_read_as_male() -> None:
    """#20: a substring test matched "male" inside "female"."""
    assert run(sex="female")[:2] == ("pass", [])
    assert run(sex="male")[1] == ["CENTURY_SEX_MISMATCH"]


def test_born_in_the_1900s_uses_digits_0_and_1() -> None:
    assert run(id_number="001195000123", dob="01/01/1995", sex="Nữ")[0] == "pass"
    assert run(id_number="001095000123", dob="01/01/1995", sex="Nam")[0] == "pass"


def test_expiry_today_is_still_valid() -> None:
    assert run(expiry_date="2026-11-18")[0] == "pass"


def test_a_card_without_expiry_passes_from_age_60() -> None:
    """Cards issued from age 60 read "Không thời hạn"."""
    old = {"id_number": "001066000123", "dob": "18/11/1966", "sex": "Nam"}
    assert run(**old, expiry_date="KHÔNG THỜI HẠN")[0] == "pass"
    assert run(**old | {"dob": "19/11/1966"}, expiry_date="Không thời hạn")[1] == [
        "EXPIRY_AGE_MISMATCH"
    ]


def test_a_card_without_expiry_under_60_is_a_hard_fail() -> None:
    assert run(expiry_date="Không thời hạn")[:2] == (
        "hard_fail",
        ["EXPIRY_AGE_MISMATCH"],
    )


def test_an_id_number_grouped_by_spaces_is_read() -> None:
    assert run(id_number="079 304 000 123")[:2] == ("pass", [])


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"dob": "15-06-2004"}, "dob"),
        ({"dob": "31/02/2004"}, "dob"),
        ({"sex": "khác"}, "sex"),
        ({"expiry_date": "never"}, "expiry_date"),
    ],
)
def test_an_unreadable_field_is_an_error_not_a_fraud_signal(
    changes: dict[str, str], field: str
) -> None:
    status, reasons, evidence = run(**changes)
    assert (status, reasons) == ("error", ["UNREADABLE_FIELD"])
    assert evidence == {"missing": [], "unreadable": [field]}


@pytest.mark.parametrize(
    "sex", [unicodedata.normalize("NFD", "Nữ"), "Nữ\u200b", " NỮ "]
)
def test_sex_is_read_in_any_unicode_form(sex: str) -> None:
    assert run(sex=sex)[:2] == ("pass", [])


@pytest.mark.parametrize("missing", ["id_number", "dob", "sex", "expiry_date"])
def test_a_missing_field_is_an_error_not_a_pass(missing: str) -> None:
    status, reasons, evidence = run(**{missing: " "})
    assert (status, reasons) == ("error", ["MISSING_FIELD"])
    assert evidence == {"missing": [missing], "unreadable": []}


def test_no_fields_at_all_is_an_error() -> None:
    r = CHECK.run(CheckInput(subject_id="case-1", as_of=TODAY), CFG)
    assert r.status == "error"
    assert r.score is None


@pytest.mark.parametrize("changes", [{}, {"id_number": "003304000123"}])
def test_evidence_holds_only_the_last_three_digits(changes: dict[str, str]) -> None:
    _, _, evidence = run(**changes)
    assert evidence == {"id_masked": "***123"}
