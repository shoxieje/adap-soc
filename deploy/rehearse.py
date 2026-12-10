"""Exercise synthetic onboarding through the private API and real job worker.

Run only on a disposable project: DEPLOY_ENV=... make deploy-rehearse.
Creates 24 synthetic applicants. Does not reset or delete existing data.
"""

import hashlib
import json
import os
import time
import uuid
from collections import Counter
from pathlib import Path

import httpx
from sqlalchemy import text
from sqlmodel import Session, col, select

from app.core.config import settings
from app.core.db import engine
from app.models import Capture, CheckRun, OnboardingSession
from ekyc.checks.registry import ONBOARDING_CHECKS


def upload_canaries(client: httpx.Client) -> list[dict[str, str]]:
    root = Path(settings.DEMO_SAMPLES_DIR) / "release-canaries"
    manifest = json.loads((root / "manifest.json").read_text())
    assert len(manifest) == 6, "Run make deploy-prepare before rehearsal"
    outcomes = []
    for probe in manifest:
        data = (root / probe["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == probe["sha256"], (
            "Canary hash mismatch"
        )
        email, password = (
            f"synthetic-release-{uuid.uuid4().hex}@example.com",
            f"Aa1-{uuid.uuid4().hex}",  # upper, lower and digit (signup policy)
        )
        response = client.post(
            "/api/v1/users/signup", json={"email": email, "password": password}
        )
        response.raise_for_status()
        owner = response.json()["id"]
        response = client.post(
            "/api/v1/login/access-token", data={"username": email, "password": password}
        )
        response.raise_for_status()
        headers = {
            "Authorization": f"Bearer {response.json()['access_token']}",
            "Idempotency-Key": uuid.uuid4().hex,
        }
        url = f"/api/v1/captures/card/{probe['side']}"
        files = {"image": (probe["file"], data, "image/jpeg")}
        response = client.post(url, headers=headers, files=files)
        response.raise_for_status()
        result = response.json()
        retry = client.post(url, headers=headers, files=files)
        retry.raise_for_status()
        assert retry.json() == result, "Upload retry changed the persisted result"
        admission = result["admission"]
        assert (admission["action"], admission["code"]) == (
            probe["action"],
            probe["code"],
        ), f"Canary {probe['name']}: {admission['action']}/{admission['code']}"
        with Session(engine) as session:
            capture = session.get(Capture, result["capture_id"])
            assert capture is not None and str(capture.owner_id) == owner
            assert capture.admission == admission, "Upload feedback was not persisted"
        outcomes.append(
            {
                "probe": probe["name"],
                "action": admission["action"],
                "code": admission["code"],
            }
        )
    return outcomes


def verify_checks(runs: list[CheckRun], case_ids: list[str]) -> list[CheckRun]:
    gates = ("capture_quality", "document_type", "quality_gate")
    for case_id in case_ids:
        case_runs = sorted(
            (run for run in runs if run.case_id == case_id),
            key=lambda run: run.created_at,
        )
        names = {run.check_name for run in case_runs}
        assert len(names) == len(case_runs), "A check was recorded more than once"
        expected = set(ONBOARDING_CHECKS)
        by_name = {run.check_name: run for run in case_runs}
        for index, gate in enumerate(gates):
            assert gate in by_name, f"Missing admission gate: {gate}"
            if by_name[gate].status != "pass":
                expected = set(gates[: index + 1])
                break
        assert names == expected, "Incomplete checks or downstream admission bypass"
        prefix = tuple(run.check_name for run in case_runs[:3])
        assert prefix == gates[: len(prefix)], "Invalid admission gate order"
    # Mixed synthetic dossiers can have ambiguous card portraits or unreadable OCR fields.
    # Those are documented input failures; model/server/crash errors must still fail rehearsal.
    input_failures = {
        "face_match": {"MULTIPLE_FACES_ON_CARD"},
        "blacklist": {"IDENTITY_FIELDS_UNREADABLE"},
    }
    errors = [run for run in runs if run.status == "error"]
    unexpected = [
        run
        for run in errors
        if not run.reasons
        or not set(run.reasons) <= input_failures.get(run.check_name, set())
    ]
    assert not unexpected, (
        f"Unexpected check errors: {[(run.check_name, run.reasons) for run in unexpected]}"
    )
    return errors


def main() -> None:
    assert os.environ.get("LLM_PROVIDER", "disabled") == "disabled", (
        "Rehearsal requires LLM disabled"
    )
    start = time.monotonic()
    with httpx.Client(base_url="http://backend:8000", timeout=60) as client:
        canaries = upload_canaries(client)
        login = client.post(
            "/api/v1/login/access-token",
            data={
                "username": settings.FIRST_SUPERUSER,
                "password": settings.FIRST_SUPERUSER_PASSWORD,
            },
        )
        login.raise_for_status()
        headers = {
            "Authorization": f"Bearer {login.json()['access_token']}",
            "Idempotency-Key": str(uuid.uuid4()),
        }
        response = client.post(
            "/api/v1/admin/pipeline/seed-onboarding",
            json={"count": 24},
            headers=headers,
        )
        response.raise_for_status()
        seeded = response.json()
        assert seeded["enqueued"] == 24 and not seeded["rejected"], (
            "Synthetic cohort must be available"
        )
        repeated = client.post(
            "/api/v1/admin/pipeline/seed-onboarding",
            json={"count": 24},
            headers=headers,
        )
        repeated.raise_for_status()
        assert repeated.json() == seeded, "Idempotent retry changed the submission"

    deadline = time.monotonic() + 300
    while True:
        with Session(engine) as session:
            cases = session.exec(
                select(OnboardingSession).where(
                    col(OnboardingSession.case_id).in_(seeded["case_ids"])
                )
            ).all()
            statuses = Counter(case.status for case in cases)
            failed = session.execute(
                text("SELECT count(*) FROM procrastinate_jobs WHERE status = 'failed'")
            ).scalar_one()
        assert not failed, "A background job failed"
        if len(cases) == 24 and all(case.status != "submitted" for case in cases):
            break
        assert time.monotonic() < deadline, (
            f"Onboarding did not finish: {dict(statuses)}"
        )
        time.sleep(2)

    with Session(engine) as session:
        runs = session.exec(
            select(CheckRun).where(col(CheckRun.case_id).in_(seeded["case_ids"]))
        ).all()

    errors = verify_checks(list(runs), seeded["case_ids"])
    admitted_cases = sum(
        sum(run.case_id == case_id for run in runs) == len(ONBOARDING_CHECKS)
        for case_id in seeded["case_ids"]
    )
    assert admitted_cases > 0, "Cohort exercised no complete onboarding path"
    print(
        json.dumps(
            {
                "cases": len(cases),
                "upload_canaries": canaries,
                "checks": len(runs),
                "admitted_cases": admitted_cases,
                "statuses": dict(statuses),
                "input_errors": dict(
                    Counter(reason for run in errors for reason in run.reasons)
                ),
                "unexpected_check_errors": 0,
                "idempotent_retry": "pass",
                "wall_seconds": round(time.monotonic() - start, 1),
            }
        )
    )


if __name__ == "__main__":
    main()
