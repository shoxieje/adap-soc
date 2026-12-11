"""The review queue on real Postgres: a played replay day fills it, ranked by score; a reviewer
claims a case and decides it once, with a reason code, and the decision is audited."""

import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event
from sqlmodel import Session, select

from app.api.routes.captures import get_store
from app.core.config import settings
from app.core.db import engine
from app.models import (
    AuditEventRow,
    Capture,
    CaptureKind,
    CheckRun,
    OnboardingSession,
    User,
)
from app.stores.audit import SqlAuditLog
from app.stores.cases import SqlCaseStore, SqlDecisionStore
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.decision import Decision, RuleHit
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.links import sign_image_token
from ekyc.storage.store import new_ref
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
    client: TestClient, staff_token_headers: dict[str, str]
) -> None:
    h = staff_token_headers
    _play_a_day(client, h)

    queue = client.get(API, headers=h, params={"status": "open"}).json()
    assert queue and all(i["case"]["kind"] == "transaction_alert" for i in queue)
    # An alert has no policy decision: it gets one only when a reviewer decides it.
    assert all(i["decision"] is None for i in queue)
    scores = [i["alert"]["score"] for i in queue]
    assert scores == sorted(scores, reverse=True)
    assert all(i["alert"]["case_id"] == i["case"]["case_id"] for i in queue)


def test_an_alert_case_returns_structured_investigation_evidence(
    client: TestClient, staff_token_headers: dict[str, str]
) -> None:
    h = staff_token_headers
    _play_a_day(client, h)
    case_id = client.get(API, headers=h).json()[0]["case"]["case_id"]

    response = client.get(f"{API}/{case_id}", headers=h)
    assert response.status_code == 200
    page = response.json()
    (note,) = page["notes"]

    assert note["alert_id"] == page["alert"]["alert_id"]
    assert note["summary"] is note["prompt_version"] is None
    assert note["provenance_checked"] and note["tool_call_ids"]
    assert "text" not in note
    facts = note["facts"]
    assert facts["account_id"] == page["alert"]["account_id"]
    assert facts["sent_count"] > 0
    assert all(isinstance(total["amount"], str) for total in facts["sent_totals"])
    assert note["reasons"]
    assert all(
        reason["description"] and reason["merged"] >= 1 for reason in note["reasons"]
    )


def test_a_reviewer_claims_then_decides_once_and_the_decision_is_audited(
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    h = staff_token_headers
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
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    h = staff_token_headers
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


def _check_run(
    case_id: str, check_name: str, status: str, created_at: datetime
) -> CheckRun:
    return CheckRun(
        case_id=case_id,
        source="app",
        trace_id=uuid.uuid4().hex[:16],
        check_name=check_name,
        input_refs={},
        input_hash="h",
        status=status,
        score=None,
        direction="higher_is_safer",
        reasons=[],
        evidence={},
        model_version="test/v1",
        latency_ms=1,
        timings_ms={},
        cold_start=False,
        content_hash="c",
        created_at=created_at,
    )


def test_an_onboarding_item_counts_the_latest_run_of_each_check(
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    cid = f"onb-{uuid.uuid4().hex[:8]}"
    SqlCaseStore(db).open_for_applicant(
        case_id=cid,
        applicant_id=f"app-{cid}",
        opened_at=datetime(2002, 1, 1, tzinfo=UTC),
    )
    first, retake = datetime(2002, 1, 1, tzinfo=UTC), datetime(2002, 1, 2, tzinfo=UTC)
    for row in [
        _check_run(cid, "quality", "fail", first),
        _check_run(
            cid, "quality", "pass", retake
        ),  # the retake counts, not the first run
        _check_run(cid, "face_match", "grey", first),
        _check_run(cid, "liveness", "pass", first),
    ]:
        db.add(row)
    db.commit()

    listed = client.get(
        API, headers=staff_token_headers, params={"kind": "onboarding", "limit": 500}
    ).json()
    item = next(i for i in listed if i["case"]["case_id"] == cid)
    assert item["checks"] == {"passed": 2, "total": 3}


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
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    h = staff_token_headers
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
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    h = staff_token_headers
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


def test_open_counts_count_undecided_cases_of_each_kind(
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    h = staff_token_headers
    _play_a_day(client, h)

    def counts() -> dict[str, int]:
        r = client.get(f"{API}/open-counts", headers=h)
        assert r.status_code == 200
        return r.json()  # type: ignore[no-any-return]

    before = counts()
    open_alerts = client.get(
        API, headers=h, params={"status": ["open", "in_review"], "limit": 500}
    ).json()
    assert before["transaction_alert"] == len(open_alerts) > 0

    # a claimed alert is still open; a decided one is not
    case_id = open_alerts[0]["case"]["case_id"]
    assert _post(client, f"/{case_id}/claim", h).status_code == 200
    assert counts()["transaction_alert"] == before["transaction_alert"]
    decided = _post(
        client,
        f"/{case_id}/decision",
        h,
        json={"action": "reject", "reason_code": "STRUCTURING"},
    )
    assert decided.status_code == 200
    assert counts()["transaction_alert"] == before["transaction_alert"] - 1

    store = SqlCaseStore(db)
    ids = [f"onb-{uuid.uuid4().hex[:8]}" for _ in range(2)]
    for cid in ids:
        store.open_for_applicant(
            case_id=cid, applicant_id=f"app-{cid}", opened_at=datetime.now(UTC)
        )
    SqlDecisionStore(db).record(_policy_amber(ids[1]))
    store.mark_decided(ids[1], "dec-x")
    db.commit()

    assert counts()["onboarding"] == before["onboarding"] + 1

    # a new replay run starts with none: the old run's alerts are not counted
    _replay_post(client, "/reset", h, json={"business_start": "2026-12-23"})
    assert counts()["transaction_alert"] == 0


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


def _onboarding_case_with_photos(
    db: Session,
) -> tuple[str, dict[str, bytes], dict[str, str]]:
    user = db.exec(select(User).where(User.email == settings.EMAIL_TEST_USER)).one()
    store, now = get_store(), datetime.now(UTC)
    expected = {
        "card_front": b"\xff\xd8\xff\xe0front-jpeg",
        "card_back": b"\xff\xd8\xff\xe0back-jpeg",
        "face": b"\xff\xd8\xff\xe0face-still-jpeg",
    }
    refs = {k: new_ref("img") for k in expected}
    for k, data in expected.items():
        store.put(refs[k], data)

    front_id, back_id, live_id = new_capture_id(), new_capture_id(), new_capture_id()
    for side, cid, ref in (
        ("front", front_id, refs["card_front"]),
        ("back", back_id, refs["card_back"]),
    ):
        save_capture(
            store,
            CardCapture(
                capture_id=cid,
                side="front" if side == "front" else "back",
                image=ref,
                mime="image/jpeg",
                width=640,
                height=480,
                captured_at=now,
            ),
        )
    save_capture(
        store,
        LivenessCapture(
            capture_id=live_id,
            session_nonce="nonce-test",
            challenge=["straight"],
            still=refs["face"],
            frames=[LivenessFrame(t_ms=0, image=refs["face"])],
            decode_fps=10,
            duration_ms=1000,
            width=640,
            height=480,
        ),
    )
    for cid, kind in (
        (front_id, CaptureKind.card_front),
        (back_id, CaptureKind.card_back),
        (live_id, CaptureKind.liveness),
    ):
        db.add(Capture(id=cid, owner_id=user.id, kind=kind))
    case_id = f"onb-{uuid.uuid4().hex[:8]}"
    db.add(
        OnboardingSession(
            case_id=case_id,
            owner_id=user.id,
            status="in_review",
            front_capture_id=front_id,
            back_capture_id=back_id,
            liveness_capture_id=live_id,
        )
    )
    SqlCaseStore(db).open_for_applicant(
        case_id=case_id, applicant_id=str(user.id), opened_at=now
    )
    db.commit()
    return case_id, expected, refs


def _image_view_events(
    db: Session, case_id: str
) -> list[tuple[AuditEventRow, dict[str, Any]]]:
    db.expire_all()
    audit = SqlAuditLog(db)
    rows = db.exec(
        select(AuditEventRow).where(AuditEventRow.type == "case.images_viewed")
    ).all()
    return [
        (e, p)
        for e in rows
        if (p := audit.get_payload(e.payload_ref)) is not None
        and p.get("case_id") == case_id
    ]


def test_reviewer_views_case_images_through_signed_links_and_view_is_audited(
    client: TestClient,
    staff_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
    db: Session,
) -> None:
    case_id, expected, refs = _onboarding_case_with_photos(db)
    assert (
        client.get(
            f"{API}/{case_id}/images", headers=normal_user_token_headers
        ).status_code
        == 403
    )

    r = client.get(f"{API}/{case_id}/images", headers=staff_token_headers)
    assert r.status_code == 200
    items = r.json()["images"]
    assert [i["kind"] for i in items] == ["card_front", "card_back", "face"]

    (event_row, payload) = _image_view_events(db, case_id)[0]
    assert len(_image_view_events(db, case_id)) == 1
    assert event_row.actor.startswith("reviewer:")
    assert payload == {"case_id": case_id, "kinds": ["card_front", "card_back", "face"]}
    assert all(ref not in str(payload) for ref in refs.values())

    for item in items:
        img = client.get(item["url"])
        assert img.status_code == 200 and img.content == expected[item["kind"]]
        assert img.headers["content-type"] == "image/jpeg"
        assert img.headers["cache-control"] == "no-store"
        assert img.headers["referrer-policy"] == "no-referrer"
        assert img.headers["x-content-type-options"] == "nosniff"
    assert len(_image_view_events(db, case_id)) == 1

    get_store().delete(refs["face"])
    face_url = next(i["url"] for i in items if i["kind"] == "face")
    gone = client.get(face_url)
    assert gone.status_code == 410 and gone.json()["detail"] == {"code": "IMAGE_GONE"}

    expired = sign_image_token(
        key=settings.IMAGE_STORE_KEY,
        ref=refs["card_front"],
        sub="reviewer-1",
        exp=int(time.time()) - 1,
    )
    resp = client.get(f"{settings.API_V1_STR}/images/{expired}")
    assert resp.status_code == 404 and resp.json()["detail"] == {"code": "LINK_INVALID"}


def test_case_images_rejects_unknown_and_transaction_alert_cases(
    client: TestClient, staff_token_headers: dict[str, str]
) -> None:
    h = staff_token_headers
    missing = client.get(f"{API}/missing/images", headers=h)
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "CASE_NOT_FOUND"

    _play_a_day(client, h)
    alert_case_id = client.get(API, headers=h).json()[0]["case"]["case_id"]
    conflict = client.get(f"{API}/{alert_case_id}/images", headers=h)
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["code"] == "NOT_AN_ONBOARDING_CASE"


def test_an_erased_capture_gets_no_link_and_the_rest_still_show(
    client: TestClient, staff_token_headers: dict[str, str], db: Session
) -> None:
    case_id, _, refs = _onboarding_case_with_photos(db)
    onboarding = db.get(OnboardingSession, case_id)
    assert onboarding is not None
    front_id = onboarding.front_capture_id
    store = get_store()
    store.delete(f"cap-{front_id}")
    store.delete(refs["card_front"])

    r = client.get(f"{API}/{case_id}/images", headers=staff_token_headers)
    assert r.status_code == 200
    assert [i["kind"] for i in r.json()["images"]] == ["card_back", "face"]
    (_, payload) = _image_view_events(db, case_id)[0]
    assert payload["kinds"] == ["card_back", "face"]
