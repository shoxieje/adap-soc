import json
import sqlite3
import uuid

from datetime import datetime, timezone
from pathlib import Path


PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CASES_FILE = PROJECT_DIR / "data" / "mock_cases.json"
DEFAULT_DATABASE = PROJECT_DIR / "data" / "registration.db"


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def _load_case(case_id, cases_file=DEFAULT_CASES_FILE):
    with open(cases_file, encoding="utf-8") as file:
        cases = json.load(file)

    for case in cases:
        if case["case_id"] == case_id:
            return case

    raise ValueError(f"Unknown mock case: {case_id}")


def _decision_for(case):
    if (
        case["ocr_status"] == "FAILED"
        or case["liveness_status"] == "FAIL"
        or (
            case["face_match_score"] is not None
            and case["face_match_score"] < 0.60
        )
        or case["data_consistency"] is False
    ):
        return "AMBER"

    if (
        case["face_match_score"] is not None
        and case["face_match_score"] >= 0.85
        and case["data_consistency"] is True
    ):
        return "GREEN"

    return "AMBER"


def _checks_for(case):
    face_score = case["face_match_score"]
    consistency = case["data_consistency"]

    return [
        {
            "step": "ocr",
            "status": "passed" if case["ocr_status"] == "SUCCESS" else "failed",
            "value": case["ocr_status"],
        },
        {
            "step": "face_match",
            "status": (
                "passed"
                if face_score is not None and face_score >= 0.85
                else "review_required"
                if face_score is not None and face_score >= 0.60
                else "failed"
            ),
            "value": face_score,
        },
        {
            "step": "liveness",
            "status": "passed" if case["liveness_status"] == "PASS" else "failed",
            "value": case["liveness_status"],
        },
        {
            "step": "data_consistency",
            "status": (
                "passed"
                if consistency is True
                else "incomplete"
                if consistency is None
                else "failed"
            ),
            "value": consistency,
        },
    ]


def _initialize_database(connection):
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS customers (
            customer_id TEXT PRIMARY KEY,
            full_name TEXT NOT NULL,
            date_of_birth TEXT NOT NULL,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS profiles (
            profile_id TEXT PRIMARY KEY,
            customer_id TEXT NOT NULL,
            case_id TEXT NOT NULL,
            document_number TEXT NOT NULL,
            status TEXT NOT NULL,
            decision TEXT NOT NULL,
            checks_json TEXT NOT NULL,
            expected_decision TEXT,
            expected_decision_match INTEGER,
            created_at TEXT NOT NULL,
            FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
        );

        CREATE INDEX IF NOT EXISTS profiles_customer_id_idx
            ON profiles(customer_id);
        """
    )


def run_registration_test(
    case_id,
    cases_file=DEFAULT_CASES_FILE,
    database=DEFAULT_DATABASE,
):
    case = _load_case(case_id, cases_file)
    checks = _checks_for(case)
    decision = _decision_for(case)
    expected_decision = case.get("expected_decision")
    created_at = _timestamp()

    customer_id = f"CUSTOMER_{case['case_id']}"
    profile_id = str(uuid.uuid4())
    profile_status = "APPROVED" if decision == "GREEN" else "REVIEW_REQUIRED"
    expected_decision_match = (
        decision == expected_decision
        if expected_decision is not None
        else None
    )

    database = Path(database)
    database.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(database)
    try:
        _initialize_database(connection)
        connection.execute(
            """
            INSERT INTO customers (
                customer_id, full_name, date_of_birth, created_at
            ) VALUES (?, ?, ?, ?)
            ON CONFLICT(customer_id) DO UPDATE SET
                full_name = excluded.full_name,
                date_of_birth = excluded.date_of_birth
            """,
            (
                customer_id,
                case["full_name"],
                case["date_of_birth"],
                created_at,
            ),
        )
        connection.execute(
            """
            INSERT INTO profiles (
                profile_id, customer_id, case_id, document_number,
                status, decision, checks_json, expected_decision,
                expected_decision_match, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                profile_id,
                customer_id,
                case["case_id"],
                case["document_number"],
                profile_status,
                decision,
                json.dumps(checks, ensure_ascii=False),
                expected_decision,
                (
                    int(expected_decision_match)
                    if expected_decision_match is not None
                    else None
                ),
                created_at,
            ),
        )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()

    return {
        "status": "COMPLETED",
        "customer_id": customer_id,
        "profile_id": profile_id,
        "case_id": case["case_id"],
        "profile_status": profile_status,
        "decision": decision,
        "checks": checks,
        "expected_decision": expected_decision,
        "expected_decision_match": expected_decision_match,
        "created_at": created_at,
    }
