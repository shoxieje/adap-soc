"""Unit tests for AML legal hold, blob cleanup, and audit logging on account deletion."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest
from fastapi import HTTPException
from sqlmodel import Session

from app import privacy
from app.api.routes.users import delete_user, delete_user_me
from app.models import Role, User
from ekyc.contracts.capture import CardCapture
from ekyc.contracts.liveness import LivenessCapture, LivenessFrame
from ekyc.storage.captures import new_capture_id, save_capture
from ekyc.storage.store import ImageStore, StoreError, new_ref


class _FakeResult:
    def __init__(self, items: list[Any]) -> None:
        self._items = items

    def one_or_none(self) -> Any:
        return self._items[0] if self._items else None

    def first(self) -> Any:
        return self._items[0] if self._items else None

    def all(self) -> list[Any]:
        return list(self._items)


class _FakeSession:
    """Minimal Session stand-in that records call order and serves scripted exec() results."""

    def __init__(self, exec_results: list[list[Any]]) -> None:
        self._exec_results = list(exec_results)
        self.events: list[str] = []
        self.deleted: list[Any] = []
        self.fail_on_commit = False

    def exec(self, _stmt: Any) -> _FakeResult:
        if not self._exec_results:
            return _FakeResult([])
        return _FakeResult(self._exec_results.pop(0))

    def delete(self, obj: Any) -> None:
        self.events.append("delete_user")
        self.deleted.append(obj)

    def commit(self) -> None:
        self.events.append("commit")
        if self.fail_on_commit:
            raise RuntimeError("db commit failed")

    def rollback(self) -> None:
        self.events.append("rollback")


class _RecordingAuditLog:
    records: list[dict[str, Any]] = []

    def __init__(self, _session: Any) -> None:
        pass

    def append(
        self,
        *,
        actor: str,
        event_type: str,
        payload: dict[str, Any],
    ) -> None:
        self.records.append(
            {"actor": actor, "event_type": event_type, "payload": payload}
        )


def _make_store(tmp_path: Path) -> ImageStore:
    return ImageStore(tmp_path / "blobs", "0" * 64)


def _seed_card_capture(store: ImageStore) -> tuple[str, list[str]]:
    img_ref = new_ref("img")
    store.put(img_ref, b"synthetic-card-bytes")
    cid = new_capture_id()
    cap = CardCapture(
        capture_id=cid,
        side="front",
        image=img_ref,
        mime="image/jpeg",
        width=640,
        height=480,
        captured_at=datetime.now(UTC),
    )
    save_capture(store, cap)
    return cid, [img_ref, f"cap-{cid}"]


def _seed_liveness_capture(store: ImageStore) -> tuple[str, list[str]]:
    frame_ref = new_ref("img")
    still_ref = new_ref("img")
    store.put(frame_ref, b"synthetic-frame-bytes")
    store.put(still_ref, b"synthetic-still-bytes")
    cid = new_capture_id()
    live = LivenessCapture(
        capture_id=cid,
        session_nonce=str(uuid.uuid4()),
        challenge=["turn_left", "straight"],
        still=still_ref,
        frames=[LivenessFrame(t_ms=0, image=frame_ref)],
        decode_fps=10,
        duration_ms=200,
        width=640,
        height=480,
    )
    save_capture(store, live)
    return cid, [frame_ref, still_ref, f"cap-{cid}"]


def _make_user(role: Role = Role.applicant) -> User:
    return User(
        id=uuid.uuid4(),
        email="applicant@example.com",
        hashed_password="hash",
        role=role,
        full_name="Synthetic User",
    )


def test_erase_and_delete_user_blocks_verified_applicant_on_legal_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    _, blobs = _seed_card_capture(store)
    user = _make_user()
    session = _FakeSession([[user]])

    monkeypatch.setattr(privacy, "has_verified_session", lambda _s, _uid: True)
    monkeypatch.setattr(privacy, "has_session_in_progress", lambda _s, _uid: False)

    with pytest.raises(privacy.LegalHoldError):
        privacy.erase_and_delete_user(
            cast(Session, session),
            user.id,
            actor=f"applicant:{user.id}",
            store=store,
        )

    assert session.deleted == []
    assert "commit" not in session.events
    assert "rollback" in session.events
    for ref in blobs:
        assert store.get(ref)


def test_erase_and_delete_user_blocks_bank_account_holder_on_legal_hold(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # a seeded customer holds an AML-monitored account but has no onboarding session
    user = _make_user()
    session = _FakeSession([[user], ["B001/A001"]])

    monkeypatch.setattr(privacy, "has_verified_session", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_session_in_progress", lambda _s, _uid: False)

    with pytest.raises(privacy.LegalHoldError):
        privacy.erase_and_delete_user(
            cast(Session, session),
            user.id,
            actor=f"reviewer:{uuid.uuid4()}",
        )

    assert session.deleted == []
    assert "commit" not in session.events


def test_erase_and_delete_user_blocks_while_submitted_session_is_in_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    _, blobs = _seed_card_capture(store)
    user = _make_user()
    session = _FakeSession([[user]])

    monkeypatch.setattr(privacy, "has_verified_session", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_bank_account", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_session_in_progress", lambda _s, _uid: True)

    with pytest.raises(privacy.SessionInProgressError):
        privacy.erase_and_delete_user(
            cast(Session, session),
            user.id,
            actor=f"applicant:{user.id}",
            store=store,
        )

    assert session.deleted == []
    assert "commit" not in session.events
    assert "rollback" in session.events
    for ref in blobs:
        assert store.get(ref)


def test_erase_and_delete_user_returns_false_when_user_missing(
    tmp_path: Path,
) -> None:
    store = _make_store(tmp_path)
    session = _FakeSession([[]])
    deleted = privacy.erase_and_delete_user(
        cast(Session, session),
        uuid.uuid4(),
        actor="applicant:missing",
        store=store,
    )
    assert deleted is False
    assert session.deleted == []
    assert "commit" not in session.events


def test_erase_and_delete_user_erases_sessions_draft_blobs_and_audits_after_commit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    sess_cap_id, sess_blobs = _seed_card_capture(store)
    draft_cap_id, draft_blobs = _seed_liveness_capture(store)
    shared_cap_id, shared_blobs = _seed_card_capture(store)
    user = _make_user()

    # Scripted exec() calls:
    # 1. lock User row
    # 2. OnboardingSession case_ids
    # 3. remaining draft Capture ids owned by user
    # 4. shared captures referenced by other users' sessions
    # 5. delete(Capture) for unshared draft captures
    session = _FakeSession(
        [
            [user],
            ["case-unverified-1"],
            [draft_cap_id, shared_cap_id],
            [(shared_cap_id, None, None)],
            [],
        ]
    )

    monkeypatch.setattr(privacy, "has_verified_session", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_bank_account", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_session_in_progress", lambda _s, _uid: False)
    _RecordingAuditLog.records = []
    monkeypatch.setattr(privacy, "SqlAuditLog", _RecordingAuditLog)

    def fake_erase_onboarding(
        _s: Any,
        cid: str,
        reason: str,
        *,
        store: ImageStore | None = None,
        pending_blobs: list[str] | None = None,
    ) -> bool:
        assert cid == "case-unverified-1"
        assert reason == "request"
        assert store is not None
        assert pending_blobs is not None
        pending_blobs.extend(privacy.capture_blob_refs(store, sess_cap_id))
        session.events.append("erase_onboarding")
        return True

    monkeypatch.setattr(privacy, "erase_onboarding", fake_erase_onboarding)

    real_delete_blobs = privacy.delete_blobs

    def tracking_delete_blobs(s: ImageStore, refs: Any) -> None:
        session.events.append("delete_blobs")
        real_delete_blobs(s, refs)

    monkeypatch.setattr(privacy, "delete_blobs", tracking_delete_blobs)

    deleted = privacy.erase_and_delete_user(
        cast(Session, session),
        user.id,
        actor=f"applicant:{user.id}",
        store=store,
    )

    assert deleted is True
    assert session.deleted == [user]
    # Blobs MUST only be deleted AFTER commit.
    assert session.events.index("commit") < session.events.index("delete_blobs")
    assert session.events.index("erase_onboarding") < session.events.index(
        "delete_user"
    )

    for ref in (*sess_blobs, *draft_blobs):
        with pytest.raises(StoreError):
            store.get(ref)
    # Capture shared with another owner's session must NOT be deleted.
    for ref in shared_blobs:
        assert store.get(ref)

    assert len(_RecordingAuditLog.records) == 1
    ev = _RecordingAuditLog.records[0]
    assert ev["actor"] == f"applicant:{user.id}"
    assert ev["event_type"] == privacy.ACCOUNT_DELETED
    assert ev["payload"] == {
        "user_id": str(user.id),
        "erased_sessions": 1,
        "erased_draft_captures": 1,
    }
    # No PII (email, full_name) in audit payload.
    assert user.email not in str(ev["payload"])
    assert "Synthetic User" not in str(ev["payload"])


def test_erase_and_delete_user_keeps_blobs_if_commit_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    draft_cap_id, draft_blobs = _seed_card_capture(store)
    user = _make_user()
    session = _FakeSession([[user], [], [draft_cap_id], [], []])
    session.fail_on_commit = True

    monkeypatch.setattr(privacy, "has_verified_session", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_bank_account", lambda _s, _uid: False)
    monkeypatch.setattr(privacy, "has_session_in_progress", lambda _s, _uid: False)
    _RecordingAuditLog.records = []
    monkeypatch.setattr(privacy, "SqlAuditLog", _RecordingAuditLog)

    with pytest.raises(RuntimeError, match="db commit failed"):
        privacy.erase_and_delete_user(
            cast(Session, session),
            user.id,
            actor=f"applicant:{user.id}",
            store=store,
        )

    for ref in draft_blobs:
        assert store.get(ref)


def test_delete_user_me_route_maps_errors_and_blocks_staff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    reviewer = _make_user(role=Role.reviewer)
    with pytest.raises(HTTPException) as exc_staff:
        delete_user_me(
            session=cast(Session, _FakeSession([])),
            current_user=reviewer,
            store=store,
        )
    assert exc_staff.value.status_code == 403
    assert exc_staff.value.detail == "Staff accounts are not deleted by their owner"

    applicant = _make_user(role=Role.applicant)

    def raise_hold(*_args: Any, **_kwargs: Any) -> bool:
        raise privacy.LegalHoldError()

    monkeypatch.setattr("app.api.routes.users.erase_and_delete_user", raise_hold)
    with pytest.raises(HTTPException) as exc_hold:
        delete_user_me(
            session=cast(Session, _FakeSession([])),
            current_user=applicant,
            store=store,
        )
    assert exc_hold.value.status_code == 409
    hold_detail: Any = exc_hold.value.detail
    assert hold_detail == {"code": "LEGAL_HOLD"}

    def raise_in_progress(*_args: Any, **_kwargs: Any) -> bool:
        raise privacy.SessionInProgressError()

    monkeypatch.setattr("app.api.routes.users.erase_and_delete_user", raise_in_progress)
    with pytest.raises(HTTPException) as exc_prog:
        delete_user_me(
            session=cast(Session, _FakeSession([])),
            current_user=applicant,
            store=store,
        )
    assert exc_prog.value.status_code == 409
    prog_detail: Any = exc_prog.value.detail
    assert prog_detail == {"code": "SESSION_IN_PROGRESS"}

    monkeypatch.setattr(
        "app.api.routes.users.erase_and_delete_user", lambda *_a, **_k: False
    )
    with pytest.raises(HTTPException) as exc_missing:
        delete_user_me(
            session=cast(Session, _FakeSession([])),
            current_user=applicant,
            store=store,
        )
    assert exc_missing.value.status_code == 404
    assert exc_missing.value.detail == "User not found"

    monkeypatch.setattr(
        "app.api.routes.users.erase_and_delete_user", lambda *_a, **_k: True
    )
    res = delete_user_me(
        session=cast(Session, _FakeSession([])),
        current_user=applicant,
        store=store,
    )
    assert res.message == "User deleted successfully"


def test_delete_user_admin_route_enforces_legal_hold_and_self_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = _make_store(tmp_path)
    reviewer = _make_user(role=Role.reviewer)
    target_id = uuid.uuid4()

    with pytest.raises(HTTPException) as exc_self:
        delete_user(
            session=cast(Session, _FakeSession([])),
            current_user=reviewer,
            store=store,
            user_id=reviewer.id,
        )
    assert exc_self.value.status_code == 403
    assert exc_self.value.detail == "Staff accounts are not deleted by their owner"

    def raise_hold(*_args: Any, **_kwargs: Any) -> bool:
        raise privacy.LegalHoldError()

    monkeypatch.setattr("app.api.routes.users.erase_and_delete_user", raise_hold)
    with pytest.raises(HTTPException) as exc_hold:
        delete_user(
            session=cast(Session, _FakeSession([])),
            current_user=reviewer,
            store=store,
            user_id=target_id,
        )
    assert exc_hold.value.status_code == 409
    hold_detail: Any = exc_hold.value.detail
    assert hold_detail == {"code": "LEGAL_HOLD"}
