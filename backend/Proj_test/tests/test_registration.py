import json
import sqlite3

import pytest

from registration import DEFAULT_CASES_FILE, run_registration_test


def test_mock_cases_run_checks_and_persist_customers_and_profiles(tmp_path):
    with open(DEFAULT_CASES_FILE, encoding="utf-8") as file:
        cases = json.load(file)

    database = tmp_path / "registration.db"

    for case in cases:
        result = run_registration_test(case["case_id"], database=database)

        assert result["status"] == "COMPLETED"
        assert result["decision"] == case["expected_decision"]
        assert result["expected_decision_match"] is True
        assert [check["step"] for check in result["checks"]] == [
            "ocr",
            "face_match",
            "liveness",
            "data_consistency",
        ]

    with sqlite3.connect(database) as connection:
        customer_count = connection.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]
        profile_count = connection.execute(
            "SELECT COUNT(*) FROM profiles"
        ).fetchone()[0]
        invalid_foreign_keys = connection.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

    assert customer_count == len(cases)
    assert profile_count == len(cases)
    assert invalid_foreign_keys == []


def test_repeated_case_reuses_customer_and_creates_new_profile(tmp_path):
    database = tmp_path / "registration.db"

    first = run_registration_test("CASE_001", database=database)
    second = run_registration_test("CASE_001", database=database)

    assert first["customer_id"] == second["customer_id"]
    assert first["profile_id"] != second["profile_id"]

    with sqlite3.connect(database) as connection:
        customer_count = connection.execute(
            "SELECT COUNT(*) FROM customers"
        ).fetchone()[0]
        profile_count = connection.execute(
            "SELECT COUNT(*) FROM profiles"
        ).fetchone()[0]

    assert customer_count == 1
    assert profile_count == 2


def test_unknown_case_is_reported(tmp_path):
    with pytest.raises(ValueError, match="Unknown mock case"):
        run_registration_test(
            "CASE_DOES_NOT_EXIST",
            database=tmp_path / "registration.db",
        )
