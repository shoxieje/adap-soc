"""The review queue on real Postgres: a played replay day fills it, ranked by score; a reviewer
claims a case and decides it once, with a reason code, and the decision is audited."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session, select

from app.core.config import settings
from app.core.db import engine
from app.models import AuditEventRow
from app.stores.cases import SqlCaseStore, SqlDecisionStore
from ekyc.contracts.decision import Decision, RuleHit
from tests.integration.api.routes.test_replay import _post as _replay_post
from tests.integration.api.routes.test_replay import _work, synthetic  # noqa: F401

API = f"{settings.API_V1_STR}/cases"


def _post(client: TestClient, path: str, h: dict[str, str], **kw: Any) -> Any:
    return client.post(
        f"{API}{path}", headers={**h, "Idempotency-Key": uuid.uuid4().hex}, **kw
    )


def _play_a_day(client: TestClient, h: dict[str, str]) -> None:
    _replay_post(client, "/reset", h, json={"business_start": "2026-12-23"})
    _replay_post(client, "/advance", h)
    _work()


def test_a_played_day_fills_the_queue_highest_score_first(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    h = superuser_token_headers
    _play_a_day(client, h)

    queue = client.get(API, headers=h, params={"status": "open"}).json()
    assert queue and all(i["case"]["kind"] == "transaction_alert" for i in queue)
    # An alert has no policy decision: it gets one only when a reviewer decides it.
    assert all(i["decision"] is None for i in queue)
    scores = [i["alert"]["score"] for i in queue]
    assert scores == sorted(scores, reverse=True)
    assert all(i["alert"]["case_id"] == i["case"]["case_id"] for i in queue)


def test_a_reviewer_claims_then_decides_once_and_the_decision_is_audited(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    _play_a_day(client, h)
    case_id = client.get(API, headers=h).json()[0]["case"]["case_id"]

    claimed = _post(client, f"/{case_id}/claim", h)
    assert claimed.status_code == 200 and claimed.json()["status"] == "in_review"

    decided = _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "reject", "reason_code": "STRUCTURING"},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "decided" and decided.json()["decision_id"]

    page = client.get(f"{API}/{case_id}", headers=h).json()
    assert page["alert"] is not None and page["explanation"] is not None
    (decision,) = page["decisions"]
    assert decision["action"] == "reject" and decision["outcome"] == "RED"
    assert (
        decision["decided_by"] == "reviewer"
        and decision["reason_code"] == "STRUCTURING"
    )

    again = _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "approve", "reason_code": "OK"},
    )
    assert again.status_code == 409 and again.json()["detail"]["code"] == "CASE_DECIDED"
    events = db.exec(
        select(AuditEventRow).where(AuditEventRow.type == "reviewer.decided")
    ).all()
    assert any(e.actor.startswith("reviewer:") for e in events)


def test_onboarding_cases_list_oldest_first_and_a_missing_case_is_404(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    store = SqlCaseStore(db)
    ids = [f"onb-{uuid.uuid4().hex[:8]}" for _ in range(2)]
    for i, cid in enumerate(ids):
        store.open_for_applicant(
            case_id=cid,
            applicant_id=f"app-{cid}",
            opened_at=datetime(2000, 1, 1 + i, tzinfo=UTC),
        )
    db.commit()

    listed = client.get(
        API, headers=h, params={"kind": "onboarding", "limit": 500}
    ).json()
    assert [i["case"]["case_id"] for i in listed if i["case"]["case_id"] in ids] == ids
    assert all(i["alert"] is None for i in listed)
    assert client.get(f"{API}/missing", headers=h).status_code == 404


def _policy_amber(case_id: str) -> Decision:
    return Decision(
        case_id=case_id,
        outcome="AMBER",
        decided_by="policy",
        rule_trace=[
            RuleHit(
                rule="R3",
                inputs={"face_match": 0.41},
                effect="AMBER",
                flag="FACE_MISMATCH",
            )
        ],
        flags=["FACE_MISMATCH"],
        policy_version="test",
    )


def test_an_onboarding_item_carries_its_latest_decision_and_the_queue_reads_it_once(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    cases, decisions = SqlCaseStore(db), SqlDecisionStore(db)
    ids = [f"onb-{uuid.uuid4().hex[:8]}" for _ in range(3)]
    for i, cid in enumerate(ids):
        cases.open_for_applicant(
            case_id=cid,
            applicant_id=f"app-{cid}",
            opened_at=datetime(2001, 1, 1 + i, tzinfo=UTC),
        )
        decisions.record(_policy_amber(cid))
    db.commit()

    seen: list[str] = []

    def spy(*args: Any) -> None:  # (conn, cursor, statement, parameters, ...)
        seen.append(args[2])

    event.listen(engine, "before_cursor_execute", spy)
    try:
        listed = client.get(
            API, headers=h, params={"kind": "onboarding", "limit": 500}
        ).json()
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    mine = {i["case"]["case_id"]: i for i in listed if i["case"]["case_id"] in ids}
    assert set(mine) == set(ids)
    for item in mine.values():
        assert item["decision"]["decided_by"] == "policy"
        assert item["decision"]["flags"] == ["FACE_MISMATCH"]
    # One read of the decisions for the whole page, not one per case.
    assert sum('FROM "decision"' in q or "FROM decision" in q for q in seen) == 1

    claimed = _post(client, f"/{ids[0]}/claim", h)
    assert claimed.json()["status"] == "in_review"
    _post(
        client,
        f"/{ids[0]}/decision",
        h,
        json={"action": "approve", "reason_code": "OK"},
    )
    listed = client.get(
        API, headers=h, params={"kind": "onboarding", "limit": 500}
    ).json()
    first = next(i for i in listed if i["case"]["case_id"] == ids[0])
    assert first["decision"]["decided_by"] == "reviewer"  # the latest, not the first


def test_the_queue_filters_by_several_statuses(
    client: TestClient, superuser_token_headers: dict[str, str], db: Session
) -> None:
    h = superuser_token_headers
    store = SqlCaseStore(db)
    ids = [f"onb-{uuid.uuid4().hex[:8]}" for _ in range(3)]
    for i, cid in enumerate(ids):
        store.open_for_applicant(
            case_id=cid,
            applicant_id=f"app-{cid}",
            opened_at=datetime(2002, 1, 1 + i, tzinfo=UTC),
        )
    store.claim(ids[1], "reviewer-x")
    SqlDecisionStore(db).record(_policy_amber(ids[2]))
    store.mark_decided(ids[2], "dec-x")
    db.commit()

    def listed(*statuses: str) -> list[str]:
        r = client.get(
            API,
            headers=h,
            params={"kind": "onboarding", "limit": 500, "status": list(statuses)},
        )
        return [i["case"]["case_id"] for i in r.json() if i["case"]["case_id"] in ids]

    assert listed("open", "in_review") == ids[:2]
    assert listed("decided") == [ids[2]]


def test_applicants_cannot_see_or_decide_cases(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    assert client.get(API, headers=normal_user_token_headers).status_code == 403
    r = _post(
        client,
        "/x/decision",
        normal_user_token_headers,
        json={"action": "approve", "reason_code": "OK"},
    )
    assert r.status_code == 403
